import logging
import re
import time
import uuid
from typing import Any, Dict, List, Literal, Optional, Protocol, Tuple, Type, Union

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langgraph.runtime import Runtime
from langgraph.types import Send, interrupt
from pydantic import BaseModel, ValidationError

from . import prompts
from .adzuna import AdzunaAuthError, AdzunaError
from .analysis import align_extractions, apply_skill_merge, compute_stats, ground_skills, skill_display_names
from .brief import (
    allowed_numbers,
    assemble_brief,
    build_evidence,
    check_draft,
    now_iso,
    score_outlook,
    strip_unsupported,
)
from .config import Settings
from .models import (
    ADZUNA_COUNTRIES,
    BatchExtraction,
    BriefDraft,
    BroadenedPlan,
    ClarifyingQuestion,
    Evidence,
    HiringOutlook,
    HiringRequest,
    IntakeAssessment,
    MarketStats,
    QAPair,
    RunNotes,
    SearchCall,
    SearchPlan,
    SkillMerge,
    UserPreferences,
)
from .postings import merge_postings
from .state import ScoutContext, ScoutState

log = logging.getLogger(__name__)

MAX_QUESTIONS = 3
MAX_WINDOW_DAYS = 180
_PLACEHOLDER = re.compile(r"unknown|^\s*(n/?a|none|null|nothing)\s*$|[<>]|^\W*$", re.IGNORECASE)
_HINT_OPTION = re.compile(r"e\.g\.|for example|such as|city name|\.\.\.|…|<|>", re.IGNORECASE)
NO_ANSWER = "(no answer)"


class LLMProvider(Protocol):
    def structured(self, schema: Type[BaseModel]) -> Runnable: ...

    def with_tools(self, tools: List[BaseTool]) -> Runnable: ...


class ScoutNodes:
    def __init__(self, llm: LLMProvider, search_tool: BaseTool, settings: Settings) -> None:
        self.llm = llm
        self.search_tool = search_tool
        self.settings = settings


    def intake(self, state: ScoutState, runtime: Runtime[ScoutContext]) -> Dict[str, Any]:
        rounds = state.get("clarify_rounds", 0)
        final_round = rounds >= self.settings.max_clarify_rounds
        preferences = load_preferences(runtime)
        messages = [
            SystemMessage(prompts.INTAKE_SYSTEM),
            HumanMessage(
                prompts.render_intake_input(state["raw_request"], state.get("qa_log", []), final_round, preferences)
            ),
        ]
        assessment = tidy_assessment(self.llm.structured(IntakeAssessment).invoke(messages))
        assessment = drop_repeated_questions(assessment, [qa.question for qa in state.get("qa_log", [])])

        update: Dict[str, Any] = {
            "request": assessment.request,
            "assessment": assessment,
            "assumptions": assessment.assumptions,
        }
        if "started_at" not in state:
            update["started_at"] = time.time()
        no_country = assessment.request.country is None
        told_unsupported_twice = bool(assessment.unsupported_country) and rounds >= 1
        if not assessment.role_given and final_round:
            update["search_blocked"] = "No job role was given. Name the role to research."
        elif not assessment.location_given and final_round:
            update["search_blocked"] = "No location was given. Name a city and country to research."
        elif no_country and not assessment.is_clear and (final_round or told_unsupported_twice):
            covered = ", ".join(name for name, _ in ADZUNA_COUNTRIES.values())
            where = assessment.unsupported_country or f"'{assessment.request.location}'"
            update["search_blocked"] = f"Adzuna has no job data for {where}. It covers: {covered}."
        elif final_round and not assessment.is_clear:
            update["notes"] = [
                f"Still ambiguous after {rounds} clarification round(s); continued with the assumptions listed."
            ]
        if assessment.is_clear or final_round:
            update.update(settle_preferences(assessment.request, preferences, runtime))
        return update

    def route_after_intake(self, state: ScoutState) -> Literal["clarify", "plan_search", "write_brief"]:
        if state.get("search_blocked"):
            return "write_brief"
        if not state["assessment"].is_clear and state.get("clarify_rounds", 0) < self.settings.max_clarify_rounds:
            return "clarify"
        return "plan_search"


    def clarify(self, state: ScoutState) -> Dict[str, Any]:
        assessment = state["assessment"]
        round_no = state.get("clarify_rounds", 0) + 1
        reply = interrupt(
            {
                "kind": "clarification",
                "round": round_no,
                "request": state["raw_request"],
                "ambiguities": assessment.ambiguities,
                "questions": [q.model_dump() for q in assessment.questions],
            }
        )
        answers = normalise_answers(reply, len(assessment.questions))
        return {
            "clarify_rounds": round_no,
            "qa_log": [
                QAPair(round=round_no, question=q.question, answer=a)
                for q, a in zip(assessment.questions, answers)
            ],
        }


    def plan_search(self, state: ScoutState) -> Dict[str, Any]:
        request = state["request"]
        plan = self.llm.structured(SearchPlan).invoke(
            [SystemMessage(prompts.PLAN_SYSTEM), HumanMessage(prompts.render_request(request, state.get("assumptions", [])))]
        )
        plan = tidy_plan(plan, request, self.settings.min_postings)
        return {
            "plan": plan,
            "attempt": 0,
            "api_calls_this_attempt": 0,
            "postings": [],
            "messages": [
                HumanMessage(prompts.render_plan_message(plan, 0, 0, self.settings.search_call_budget))
            ],
        }

    @staticmethod
    def route_after_plan(state: ScoutState) -> Literal["review_plan", "search_agent"]:
        return "review_plan" if state.get("review_plan") else "search_agent"

    def review_plan(self, state: ScoutState) -> Dict[str, Any]:
        plan = state["plan"]
        reply = interrupt(
            {
                "kind": "plan_review",
                "plan": plan.model_dump(),
                "text": prompts.render_plan_message(plan, 0, 0, self.settings.search_call_budget),
            }
        )
        feedback = plan_feedback(reply)
        if not feedback:
            return {"notes": ["The user approved the search plan."]}

        revised = self.llm.structured(SearchPlan).invoke(
            [SystemMessage(prompts.REVISE_PLAN_SYSTEM), HumanMessage(prompts.render_revise_input(plan, feedback))]
        )
        revised = tidy_plan(revised, state["request"], self.settings.min_postings)
        titles = [v for v in revised.title_variants if not _PLACEHOLDER.search(v)]
        usable = bool(titles) and not _PLACEHOLDER.search(revised.where)
        if not usable or revised == plan:
            why = "would have left nothing to search" if not usable else "did not change the search"
            return {"notes": [f'The user\'s plan edit "{feedback}" {why}, so the original plan was kept.']}
        revised = revised.model_copy(update={"title_variants": titles})
        return {
            "plan": revised,
            "notes": [f'The user edited the search plan: "{feedback}".'],
            "messages": [
                HumanMessage(
                    "The user revised the plan; follow this one instead.\n"
                    + prompts.render_plan_message(revised, 0, 0, self.settings.search_call_budget)
                )
            ],
        }

    def search_agent(self, state: ScoutState) -> Dict[str, Any]:
        model = self.llm.with_tools([self.search_tool])
        reply = model.invoke([SystemMessage(prompts.SEARCH_SYSTEM), *state["messages"]])
        notes: List[str] = []

        if getattr(reply, "invalid_tool_calls", None):
            notes.append(f"Dropped {len(reply.invalid_tool_calls)} malformed tool call(s) from the search model.")
            reply = AIMessage(content=reply.content, tool_calls=reply.tool_calls, id=reply.id)

        if not reply.tool_calls and state.get("api_calls_this_attempt", 0) == 0:
            plan = state["plan"]
            reply = AIMessage(
                content="Searching page 1 of each title variant.",
                tool_calls=[
                    {
                        "name": self.search_tool.name,
                        "args": {
                            "keywords": variant,
                            "location": plan.where,
                            "page": 1,
                            "max_days_old": plan.max_days_old,
                            "title_only": plan.title_only,
                        },
                        "id": f"fallback_{uuid.uuid4().hex[:12]}",
                    }
                    for variant in plan.title_variants
                ],
            )
            notes.append("The search model made no tool call, so the agent searched each title variant once.")

        update: Dict[str, Any] = {"messages": [reply]}
        if notes:
            update["notes"] = notes
        return update

    @staticmethod
    def route_after_agent(state: ScoutState) -> Literal["run_tools", "check_coverage"]:
        last = state["messages"][-1]
        return "run_tools" if isinstance(last, AIMessage) and last.tool_calls else "check_coverage"

    def run_tools(self, state: ScoutState) -> Dict[str, Any]:
        last: AIMessage = state["messages"][-1]
        request, plan = state["request"], state["plan"]
        attempt = state.get("attempt", 0)
        budget = self.settings.search_call_budget
        used = state.get("api_calls_this_attempt", 0)
        postings = list(state.get("postings", []))
        blocked = state.get("search_blocked")
        replies: List[ToolMessage] = []
        calls: List[SearchCall] = []

        for call in last.tool_calls:
            def reply(text: str, status: str = "success") -> None:
                replies.append(ToolMessage(content=text, tool_call_id=call["id"], name=call["name"], status=status))

            if blocked:
                reply(f"Skipped: searching is blocked. {blocked}", "error")
                continue
            if used >= budget:
                reply("Skipped: the call budget for this attempt is used up.", "error")
                continue
            used += 1
            if call["name"] != self.search_tool.name:
                reply(f"Unknown tool '{call['name']}'. The only tool is {self.search_tool.name}.", "error")
                continue

            args = dict(call.get("args") or {})
            record = SearchCall(
                attempt=attempt,
                keywords=str(args.get("keywords", "")),
                location=str(args.get("location", "")),
                page=_as_int(args.get("page"), 1),
                max_days_old=_as_int(args.get("max_days_old"), 30),
                title_only=bool(args.get("title_only", True)),
            )
            try:
                message = self.search_tool.invoke({**call, "args": {**args, "country": request.country}})
            except AdzunaAuthError as exc:
                blocked = str(exc)
                calls.append(record.model_copy(update={"error": str(exc)}))
                reply(f"Search failed: {exc}", "error")
                continue
            except AdzunaError as exc:
                calls.append(record.model_copy(update={"error": str(exc)}))
                reply(f"Search failed: {exc} You can try once more or stop.", "error")
                continue
            except Exception as exc:
                log.exception("search_jobs failed")
                error = f"{type(exc).__name__}: {str(exc)[:200]}"
                calls.append(record.model_copy(update={"error": error}))
                reply(f"Search failed ({error}). Check the arguments.", "error")
                continue

            result = message.artifact
            postings, added = merge_postings(postings, result.postings)
            calls.append(
                record.model_copy(
                    update={
                        "total_available": result.total_available,
                        "returned": len(result.postings),
                        "new_unique": added,
                        "from_cache": result.from_cache,
                    }
                )
            )
            reply(
                f"{message.content} {added} new unique ads ({len(result.postings) - added} duplicates). "
                f"Unique total: {len(postings)} of {plan.target_postings} target. Calls left: {budget - used}."
            )

        update: Dict[str, Any] = {
            "messages": replies,
            "postings": postings,
            "search_log": calls,
            "api_calls_this_attempt": used,
        }
        if blocked and not state.get("search_blocked"):
            update["search_blocked"] = blocked
        return update

    def route_after_tools(self, state: ScoutState) -> Literal["search_agent", "check_coverage"]:
        if state.get("search_blocked") or state.get("api_calls_this_attempt", 0) >= self.settings.search_call_budget:
            return "check_coverage"
        return "search_agent"

    def check_coverage(self, state: ScoutState) -> Dict[str, Any]:
        found = len(state.get("postings", []))
        retries = state.get("attempt", 0)
        needed = self.settings.min_postings

        if state.get("search_blocked"):
            return {"coverage": "blocked", "notes": [f"Search stopped: {state['search_blocked']}"]}
        if found >= needed:
            return {"coverage": "enough"}
        if retries < self.settings.max_broaden_retries:
            return {"coverage": "broaden"}
        return {
            "coverage": "give_up",
            "notes": [
                f"Only {found} unique postings after {retries} broadening retr{'y' if retries == 1 else 'ies'} "
                f"(wanted {needed}); continued with what was found, so findings are directional."
            ],
        }

    def route_after_coverage(self, state: ScoutState) -> Union[str, List[Send]]:
        if state.get("coverage") == "broaden":
            return "broaden"
        done = {a.posting_id for a in state.get("analyses", [])}
        postings = [p for p in state.get("postings", []) if p.id not in done]
        if not postings:
            return "merge_analysis"
        size = self.settings.analysis_batch_size
        batches = [postings[i : i + size] for i in range(0, len(postings), size)]
        return [
            Send(
                "analyse_batch",
                {"request": state["request"], "postings": batch, "batch_no": n, "batch_count": len(batches)},
            )
            for n, batch in enumerate(batches, 1)
        ]

    def broaden(self, state: ScoutState) -> Dict[str, Any]:
        retry = state.get("attempt", 0) + 1
        request, old_plan = state["request"], state["plan"]
        found = len(state.get("postings", []))
        last_calls = [c for c in state.get("search_log", []) if c.attempt == retry - 1]

        proposal = self.llm.structured(BroadenedPlan).invoke(
            [
                SystemMessage(prompts.BROADEN_SYSTEM),
                HumanMessage(
                    prompts.render_broaden_input(
                        request, old_plan, last_calls, found, self.settings.min_postings,
                        retry, self.settings.max_broaden_retries,
                    )
                ),
            ]
        )
        new_plan = tidy_plan(proposal.plan, request, self.settings.min_postings, max_variants=6)
        moved = new_plan.where.strip().lower() != old_plan.where.strip().lower()
        new_plan = new_plan.model_copy(update={"where": old_plan.where})
        new_plan, forced = ensure_broader(old_plan, new_plan)
        changes = [c.strip() for c in proposal.changes if c.strip()] + forced
        if moved:
            changes = [c for c in changes if "location" not in c.lower() and "widen" not in c.lower()]
            changes.append(f"location kept as {old_plan.where}, the place the user asked for")
        return {
            "plan": new_plan,
            "attempt": retry,
            "api_calls_this_attempt": 0,
            "notes": [f"Broadening retry {retry}: " + "; ".join(changes or ["search widened"])],
            "messages": [
                HumanMessage(
                    prompts.render_plan_message(new_plan, retry, found, self.settings.search_call_budget)
                )
            ],
        }


    def analyse_batch(self, batch: Dict[str, Any]) -> Dict[str, Any]:
        postings, n, total = batch["postings"], batch["batch_no"], batch["batch_count"]

        def read(ads: List[Any]) -> BatchExtraction:
            return self.llm.structured(BatchExtraction).invoke(
                [
                    SystemMessage(prompts.ANALYSE_SYSTEM),
                    HumanMessage(prompts.render_batch(batch["request"], ads, n, total)),
                ]
            )

        try:
            analyses, missing = align_extractions(read(postings).ads, postings)
            if missing:
                skipped = [p for p in postings if p.id in set(missing)]
                more, missing = align_extractions(read(skipped).ads, skipped)
                analyses += more
        except Exception as exc:
            log.warning("Analysis batch %d failed: %s", n, exc)
            return {
                "notes": [
                    f"Analysis batch {n} of {total} failed ({type(exc).__name__}); its {len(postings)} postings "
                    "still count for volume and pay, but not for skills."
                ]
            }
        analyses, invented = ground_skills(analyses, postings)
        update: Dict[str, Any] = {"analyses": analyses}
        notes = []
        if missing:
            notes.append(
                f"Analysis batch {n} of {total}: the model skipped {len(missing)} posting(s); "
                "they count for volume and pay, but not for skills."
            )
        if invented:
            notes.append(
                f"Analysis batch {n} of {total}: left out {invented} skill mention(s) the model listed "
                "that are not in the ad's own text."
            )
        if notes:
            update["notes"] = notes
        return update

    def merge_analysis(self, state: ScoutState) -> Dict[str, Any]:
        analyses = state.get("analyses", [])
        names = skill_display_names([a for a in analyses if a.relevant])
        notes: List[str] = []
        if len(names) >= 2:
            try:
                merge = self.llm.structured(SkillMerge).invoke(
                    [
                        SystemMessage(prompts.SKILL_MERGE_SYSTEM),
                        HumanMessage(prompts.render_skill_names(sorted(names.values())[:400])),
                    ]
                )
                names = apply_skill_merge(names, [(g.canonical, g.variants) for g in merge.groups])
            except Exception as exc:
                log.warning("Skill merge failed: %s", exc)
                notes.append(f"Merging skill spellings with the model failed ({type(exc).__name__}); built-in rules were used.")

        request, plan = state.get("request"), state.get("plan")
        stats = compute_stats(
            state.get("postings", []),
            analyses,
            names,
            currency=local_currency(request),
            window_days=plan.max_days_old if plan else 30,
            search_log=state.get("search_log", []),
            want_seniority=request.seniority if request else "any",
            want_work_mode=request.work_mode if request else "any",
            lead_title=plan.title_variants[0] if plan and plan.title_variants else "",
        )
        if stats.excluded_by_request:
            notes.append(
                f"{stats.excluded_by_request} posting(s) were for the right occupation but a different seniority or "
                "work mode than requested, and were left out of the numbers."
            )

        needed, retries = self.settings.min_postings, state.get("attempt", 0)
        gap = (
            bool(state.get("postings"))
            and not state.get("search_blocked")
            and stats.relevant_postings < needed
            and retries < self.settings.max_broaden_retries
        )
        if gap:
            notes.append(
                f"Only {stats.relevant_postings} of {stats.postings_fetched} fetched postings were relevant "
                f"(wanted {needed}), so the search was broadened again."
            )
        elif state.get("postings") and stats.relevant_postings < needed and state.get("coverage") == "enough":
            notes.append(
                f"Only {stats.relevant_postings} relevant postings after {retries} broadening "
                f"retr{'y' if retries == 1 else 'ies'} (wanted {needed}), so findings are directional."
            )
        update: Dict[str, Any] = {"skill_names": names, "stats": stats, "relevance_gap": gap}
        if notes:
            update["notes"] = notes
        return update

    @staticmethod
    def route_after_merge(state: ScoutState) -> Literal["broaden", "write_brief"]:
        return "broaden" if state.get("relevance_gap") else "write_brief"


    def write_brief(self, state: ScoutState, runtime: Runtime[ScoutContext]) -> Dict[str, Any]:
        request = state["request"]
        period = state.get("pay_period", "year")
        stats = state.get("stats") or compute_stats(
            [], [], {}, currency=local_currency(request), window_days=30
        )
        facts = build_evidence(stats, period)
        outlook = score_outlook(stats)
        run_notes = self._run_notes(state, stats)

        draft = None
        if facts:
            draft, problems = self._draft_brief(request, stats, facts, outlook, period, state.get("preferences_used", []))
            run_notes.fact_check.extend(problems)

        if state.get("started_at"):
            run_notes.duration_seconds = round(time.time() - state["started_at"], 1)
        usage = getattr(getattr(runtime, "context", None), "usage", None)
        for counts in (getattr(usage, "usage_metadata", None) or {}).values():
            run_notes.input_tokens += counts.get("input_tokens", 0)
            run_notes.output_tokens += counts.get("output_tokens", 0)
        run_notes.llm_calls = getattr(usage, "calls", 0)

        brief = assemble_brief(
            request=request, stats=stats, facts=facts, outlook=outlook, draft=draft, period=period, run_notes=run_notes
        )
        if state.get("search_blocked"):
            brief = brief.model_copy(update={"summary": f"This market could not be researched: {state['search_blocked']}"})
        return {"brief": brief}

    def _draft_brief(
        self,
        request: HiringRequest,
        stats: MarketStats,
        facts: List[Evidence],
        outlook: HiringOutlook,
        period: str,
        extra_notes: List[str],
    ) -> Tuple[Optional[BriefDraft], List[str]]:
        messages = [
            SystemMessage(prompts.BRIEF_SYSTEM),
            HumanMessage(prompts.render_brief_input(request, stats, facts, outlook, period, extra_notes)),
        ]
        allowed = allowed_numbers(facts, " ".join(outlook.signals) + f" {request.role} {request.location}")
        try:
            draft = self.llm.structured(BriefDraft).invoke(messages)
        except Exception as exc:
            log.warning("Brief writing failed: %s", exc)
            return None, [f"The model could not write the brief ({type(exc).__name__}); the facts are stated directly."]

        problems = check_draft(draft, allowed, facts)
        if problems:
            listed = "\n- ".join(f"{where}: {what}" for where, what in problems.items())
            retry = messages + [
                AIMessage(content=draft.model_dump_json()),
                HumanMessage(f"Fix these problems and return the whole brief again:\n- {listed}"),
            ]
            try:
                draft = self.llm.structured(BriefDraft).invoke(retry)
                problems = check_draft(draft, allowed, facts)
            except Exception as exc:
                log.warning("Brief rewrite failed: %s", exc)
        if problems:
            draft = strip_unsupported(draft, problems.keys())
            return draft, [f"Removed after fact check: {where}: {what}" for where, what in problems.items()]
        return draft, []

    def _run_notes(self, state: ScoutState, stats: MarketStats) -> RunNotes:
        calls = state.get("search_log", [])
        searches = []
        for c in calls:
            what = f"{'title' if c.title_only else 'text'} '{c.keywords}' in {c.location}, page {c.page}, last {c.max_days_old} days"
            if c.error:
                searches.append(f"{what}: error: {c.error}")
            else:
                cached = " [from cache]" if c.from_cache else ""
                searches.append(f"{what}: {c.returned} ads, {c.new_unique} new (Adzuna total {c.total_available}){cached}")
        events = list(state.get("notes", []))
        if state.get("search_blocked") and not any(state["search_blocked"] in e for e in events):
            events.append(f"Search blocked: {state['search_blocked']}")
        model = self.settings.model + (f" (fallback: {self.settings.fallback_model})" if self.settings.fallback_model else "")
        return RunNotes(
            questions_asked=state.get("qa_log", []),
            assumptions=state.get("assumptions", []),
            preferences_used=state.get("preferences_used", []),
            search_plan=state.get("plan"),
            searches=searches,
            adzuna_calls=sum(1 for c in calls if not c.from_cache),
            postings_fetched=stats.postings_fetched,
            postings_analysed=stats.postings_analysed,
            relevant_postings=stats.relevant_postings,
            events=events,
            model=model,
            generated_at=now_iso(),
        )


def _store_and_user(runtime: Optional[Runtime]) -> Tuple[Any, str]:
    store = getattr(runtime, "store", None)
    context = getattr(runtime, "context", None)
    return store, getattr(context, "user_id", None) or "default"


def load_preferences(runtime: Optional[Runtime]) -> UserPreferences:
    store, user = _store_and_user(runtime)
    if store is None:
        return UserPreferences()
    item = store.get(("users", user), "preferences")
    try:
        return UserPreferences(**item.value) if item else UserPreferences()
    except ValidationError:
        return UserPreferences()


def settle_preferences(request: HiringRequest, saved: UserPreferences, runtime: Optional[Runtime]) -> Dict[str, Any]:
    used: List[str] = []
    period = request.pay_period or saved.pay_period or "year"
    if not request.pay_period and saved.pay_period:
        used.append(f"Pay is shown per {saved.pay_period}, as this user asked in an earlier run.")

    local = ADZUNA_COUNTRIES[request.country][1] if request.country else None
    wanted = (request.currency or saved.currency or "").upper()
    if wanted and local and wanted != local:
        source = "Requested" if request.currency else "Saved"
        used.append(
            f"{source} currency {wanted} noted, but pay stays in {local}: only Adzuna data is used, "
            "so there is no exchange-rate source to convert with."
        )

    remembered = saved.model_copy(
        update={
            k: v
            for k, v in {
                "currency": request.currency.upper() if request.currency else None,
                "pay_period": request.pay_period,
                "usual_country": request.country,
            }.items()
            if v
        }
    )
    store, user = _store_and_user(runtime)
    if store is not None and remembered != saved:
        store.put(("users", user), "preferences", remembered.model_dump())
    return {"preferences": remembered, "preferences_used": used, "pay_period": period}


def local_currency(request: Optional[HiringRequest]) -> str:
    if request and request.country:
        return ADZUNA_COUNTRIES[request.country][1]
    return "USD"


def plan_feedback(reply: Any) -> str:
    if isinstance(reply, dict):
        if reply.get("approve"):
            return ""
        reply = reply.get("feedback", "")
    text = str(reply or "").strip()
    if text.lower().strip(".! ") in {"", "ok", "okay", "yes", "y", "approve", "approved", "go", "looks good", "lgtm"}:
        return ""
    return text


def tidy_assessment(assessment: IntakeAssessment) -> IntakeAssessment:
    questions = []
    for q in assessment.questions:
        if q.question.strip():
            options = [o.strip() for o in q.options if o.strip() and not _HINT_OPTION.search(o)][:4]
            questions.append(q.model_copy(update={"options": options}))
    questions = questions[:MAX_QUESTIONS]
    is_clear = assessment.is_clear
    assumptions = list(assessment.assumptions)
    assessment = assessment.model_copy(
        update={
            "role_given": assessment.role_given and not _PLACEHOLDER.search(assessment.request.role),
            "location_given": assessment.location_given and not _PLACEHOLDER.search(assessment.request.location),
        }
    )

    named = (assessment.request.country_name or "").strip()
    covered_names = {name.lower() for name, _ in ADZUNA_COUNTRIES.values()}
    if assessment.request.country is None and not assessment.unsupported_country:
        if named and named.lower() not in covered_names | {"unknown", "usa", "uk", "united states of america", "great britain"}:
            assessment = assessment.model_copy(update={"unsupported_country": named})

    if assessment.request.country is None:
        is_clear = False
        if assessment.unsupported_country:
            questions = [country_question(assessment.unsupported_country)]
    if not assessment.role_given:
        is_clear = False
        if not any("role" in q.question.lower() or "job" in q.question.lower() or "title" in q.question.lower() for q in questions):
            questions = ([role_question()] + questions)[:MAX_QUESTIONS]
    if not assessment.location_given:
        is_clear = False
        if not any("city" in q.question.lower() or "where" in q.question.lower() or "location" in q.question.lower() for q in questions):
            questions = (questions + [country_question(None)])[-MAX_QUESTIONS:]
    if is_clear:
        questions = []
    elif not questions:
        if not assessment.role_given:
            questions = [role_question()]
        elif assessment.request.country is None or not assessment.location_given:
            questions = [country_question(assessment.unsupported_country)]
        else:
            is_clear = True
            assumptions.append("The request was taken as written (no specific question to ask).")

    return assessment.model_copy(
        update={"is_clear": is_clear, "questions": questions, "assumptions": assumptions}
    )


def role_question() -> ClarifyingQuestion:
    return ClarifyingQuestion(
        question="Which job role should I research?",
        why="The role decides which job ads are searched.",
        options=[],
    )


def drop_repeated_questions(assessment: IntakeAssessment, asked: List[str]) -> IntakeAssessment:
    settled = assessment.role_given and assessment.location_given and assessment.request.country is not None
    if assessment.is_clear or not settled or not asked:
        return assessment
    seen = [_words(q) for q in asked]

    def repeated(question: str) -> bool:
        words = _words(question)
        return any(words and len(words & old) / len(words | old) >= 0.5 for old in seen)

    fresh = [q for q in assessment.questions if not repeated(q.question)]
    if len(fresh) == len(assessment.questions):
        return assessment
    if fresh:
        return assessment.model_copy(update={"questions": fresh})
    return assessment.model_copy(
        update={
            "is_clear": True,
            "questions": [],
            "assumptions": list(assessment.assumptions) + ["Nothing new to ask, so the request was taken as the user wrote it."],
        }
    )


def country_question(unsupported: Optional[str]) -> ClarifyingQuestion:
    covered = ", ".join(name for name, _ in ADZUNA_COUNTRIES.values())
    if unsupported:
        return ClarifyingQuestion(
            question=f"Adzuna has no job data for {unsupported}. Which city in a covered country should I research instead?",
            why=f"Covered: {covered}.",
            options=[],
        )
    return ClarifyingQuestion(
        question="Which city and country should I research?",
        why=f"Job data is searched country by country. Covered: {covered}.",
        options=[],
    )


def normalise_answers(reply: Any, count: int) -> List[str]:
    if isinstance(reply, dict):
        reply = reply.get("answers", reply.get("answer", ""))
    if isinstance(reply, str):
        items = [reply] + ["(covered in the answer above)"] * (count - 1)
    elif isinstance(reply, (list, tuple)):
        items = [str(item) for item in reply]
    else:
        items = []
    answers = [(a.strip() or NO_ANSWER) for a in items[:count]]
    return answers + [NO_ANSWER] * (count - len(answers))


def tidy_plan(plan: SearchPlan, request: HiringRequest, min_target: int, max_variants: int = 4) -> SearchPlan:
    variants = [" ".join(str(raw).replace('"', " ").split()) for raw in plan.title_variants]
    variants = drop_redundant_variants([v for v in variants if v])
    return plan.model_copy(
        update={
            "title_variants": variants[:max_variants] or [request.role],
            "where": strip_country(plan.where, request.country) or request.location,
            "max_days_old": min(max(plan.max_days_old, 1), MAX_WINDOW_DAYS),
            "target_postings": min(max(plan.target_postings, min_target), 200),
        }
    )


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _words(text: str) -> frozenset:
    return frozenset(_singular(w) for w in re.findall(r"[a-z0-9]+", text.lower()))


def drop_redundant_variants(variants: List[str]) -> List[str]:
    words = [_words(v) for v in variants]
    kept = []
    for i, variant in enumerate(variants):
        if not words[i]:
            continue
        redundant = any(
            words[j] and (words[j] < words[i] or (words[j] == words[i] and j < i))
            for j in range(len(variants))
            if j != i
        )
        if not redundant:
            kept.append(variant)
    return kept


_COUNTRY_ALIASES = {"us": {"usa", "us", "u.s.", "united states of america"}, "gb": {"uk", "u.k.", "great britain"}}


def strip_country(where: str, country: Optional[str]) -> str:
    where = where.strip()
    if not country or "," not in where:
        return where
    place, _, suffix = where.rpartition(",")
    aliases = {ADZUNA_COUNTRIES.get(country, ("",))[0].lower(), country.lower()} | _COUNTRY_ALIASES.get(country, set())
    return place.strip() if place.strip() and suffix.strip().lower() in aliases else where


def ensure_broader(old: SearchPlan, new: SearchPlan) -> Tuple[SearchPlan, List[str]]:
    plan = new.model_copy(
        update={
            "max_days_old": max(new.max_days_old, old.max_days_old),
            "target_postings": old.target_postings,
        }
    )
    unchanged = (
        {v.lower() for v in plan.title_variants} <= {v.lower() for v in old.title_variants}
        and plan.where.lower() == old.where.lower()
        and plan.title_only == old.title_only
        and plan.max_days_old == old.max_days_old
    )
    if not unchanged:
        return plan, []
    if old.title_only:
        return plan.model_copy(update={"title_only": False}), ["keywords may now match the ad text, not just the title"]
    if old.max_days_old < MAX_WINDOW_DAYS:
        days = min(MAX_WINDOW_DAYS, old.max_days_old * 2)
        return plan.model_copy(update={"max_days_old": days}), [f"date window extended to {days} days"]
    return plan, [f"nothing left to widen without leaving {old.where}"]


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
