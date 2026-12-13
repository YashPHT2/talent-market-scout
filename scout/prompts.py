from typing import List, Optional, Sequence

from .models import (
    ADZUNA_COUNTRIES,
    Evidence,
    HiringOutlook,
    HiringRequest,
    MarketStats,
    Posting,
    QAPair,
    SearchCall,
    SearchPlan,
    UserPreferences,
)

_COUNTRIES = ", ".join(f"{code} ({name})" for code, (name, _) in ADZUNA_COUNTRIES.items())


INTAKE_SYSTEM = f"""You are the intake step of a talent-market research agent. Account managers at a recruitment-advertising company type a hiring request; you turn it into a structured search request and decide whether it is clear enough to research.

Job data comes from Adzuna, which covers only these countries: {_COUNTRIES}.

A request is CLEAR when one job-board search would return one coherent kind of job in one place:
1. Role: it names a specific occupation, such as "Data Analyst", "Registered Nurse" or "Backend Developer". A bare family word that spans unrelated occupations ("Engineer", "Manager", "Consultant", "Designer", "Technician") is NOT clear. A family word with a qualifier is a standard job title and IS clear, even though it has specialisms: "Marketing Manager", "Project Manager", "Sales Executive", "Software Engineer", "Accountant". Never ask which specialism of a standard title the user means; search the title as given.
2. Location: you can tell which supported country it is in, and it is a city or metro area. A whole state, province, region or country is NOT clear unless the user said they want the whole area (e.g. "anywhere in Texas"), because pay and demand differ a lot between its cities. A place name shared by several well-known places (e.g. "Cambridge") is NOT clear.

The location must come from the user. Never choose, guess or default a place they did not name, and never narrow a wide area to one city yourself. If they have named no place at all, set `location_given` to false, set is_clear to false and ask for the city and country.

If the request is not a hiring request at all (random words, a greeting, a question about something else), do not invent a role or a place from it: set is_clear to false and ask plainly which job role and which city to research. The role must come from the user too: if they have named no real job role (nothing, random words, or a made-up title that no employer advertises), set `role_given` to false, set is_clear to false and ask for the role.

Ask each thing once. A question you have already asked and had answered must not be asked again in other words; settle it from the answer. The only things worth asking again are a role or a location that the user still has not given at all.

Seniority, remote/on-site and currency are optional. Do not ask about them. Use "any" when they are not given, and leave currency null unless the user named one.

If the request is not clear:
- list each problem in `ambiguities`;
- ask at most 3 short questions, one per problem, only about things that change which job ads we search;
- give each question 2-4 likely answers in `options`; for a broad location, make the whole area one of them (e.g. "All of Texas"). Every option must be a real answer the user could pick as it stands, such as "Software Engineer" or "Austin". Never put a description, an example or a format hint in `options`; when you cannot list real answers (for instance when no place has been named at all), leave `options` empty and the user will type.

The `request` fields must always carry your final reading. If you settle "Engineer" as software engineering, `role` must say "Software Engineer", never the original vague word; the same goes for the location. The search is built from `request` alone.

Always fill `country_name` with the country the location is in, supported or not. If that country is outside the supported list, also set `unsupported_country` to its name, set country to null and is_clear to false. Do not ask which country they mean when it is already known.

`assumptions` lists only choices you made yourself (defaults you applied, how you read a vague answer), never facts the user stated.

Earlier questions and the user's answers may be included below the request. Use them and never ask the same thing twice. If an answer about the role is vague ("not sure", "any", "whatever", blank), choose the most common sensible interpretation, write it in `assumptions`, and treat that point as settled. If an answer about the location is vague, do not pick a place: when the user named a wide area, search that whole area exactly as they wrote it and say so in `assumptions`; when they named no place, ask again in different words.

When told this is the final round you cannot ask again: resolve every remaining ambiguity about the role with the most sensible interpretation, use a wide area as the user wrote it, record each choice in `assumptions`, and set is_clear to true. There are three exceptions, where is_clear stays false: a location outside the supported countries (set country to null), no place named at all (set `location_given` to false), and no real job role named at all (set `role_given` to false).

Normalise the role to how job ads title it, in title case. Spell the location the way job boards write it in English (e.g. "Bangalore", "Austin"). Set country to the two-letter code from the list above."""


def render_intake_input(
    raw_request: str, qa_log: List[QAPair], final_round: bool, preferences: Optional[UserPreferences] = None
) -> str:
    lines = [f"Hiring request: {raw_request}"]
    if preferences and preferences.usual_country:
        name = ADZUNA_COUNTRIES[preferences.usual_country][0]
        lines.append(
            f"\nThis user's earlier requests were in {name} ({preferences.usual_country}). Use that only to resolve a "
            "place name that exists in several countries; what they say now always wins."
        )
    if qa_log:
        lines.append("\nQuestions already asked, with the user's answers:")
        for qa in qa_log:
            lines.append(f"- Q{qa.round}: {qa.question}\n  A: {qa.answer}")
    if final_round:
        lines.append("\nThis is the final round: do not ask more questions (see your instructions).")
    return "\n".join(lines)


def render_request(request: HiringRequest, assumptions: Sequence[str] = ()) -> str:
    country = ADZUNA_COUNTRIES.get(request.country or "", ("unknown country", ""))[0]
    parts = [
        f"Role: {request.role}",
        f"Location: {request.location} ({country})",
        f"Seniority: {request.seniority}",
        f"Work mode: {request.work_mode}",
    ]
    if request.other_details:
        parts.append(f"Other details: {request.other_details}")
    if assumptions:
        parts.append("Already decided (do not widen beyond these): " + " | ".join(assumptions))
    return "\n".join(parts)


PLAN_SYSTEM = """You plan the job-ad search for a talent-market brief. Given a hiring request, draft a search plan.

- title_variants: 1-3 titles that job ads really use for this same occupation, most common first. Same job only: do not add neighbouring occupations, and never mix disciplines (software, civil and mechanical engineers are three different searches; if the role is still broad, pick the single most common one and say so in the rationale). Each variant must be a genuinely different title: the search matches every ad whose title contains all the words, so a variant that contains all the words of another (e.g. "Business Data Analyst" next to "Data Analyst") only repeats part of that search. Add a seniority word only if the request gives a seniority. Keep each to 1-4 plain words, no boolean operators or quotes.
- where: the place name only, as job boards write it, without the country (the country is set separately), e.g. "Bangalore", not "Bangalore, India".
- title_only: true, unless the role is so rare that title matches will be very few.
- max_days_old: 30, so the brief reflects the current market.
- target_postings: 100 for common roles; 50 for niche roles or small places.
- rationale: one sentence."""


SEARCH_SYSTEM = """You collect job ads for a market analysis by calling the search_jobs tool. Follow the search plan in the latest plan message.

- Start with page 1 of each title variant, using the plan's location, date window and title_only setting. You may request several searches at once.
- Fetch page 2 or later of a query only when Adzuna reports more ads than that query has returned so far and the unique total is still below the target.
- Stay on the plan's occupation and location. Do not search other roles or places.
- Each tool result says how many new unique ads it added and how many calls are left.

Stop when the target is reached, more pages would add little, or no calls are left: reply with one short sentence on what you found and make no tool call."""


def render_plan_message(plan: SearchPlan, attempt: int, unique_so_far: int, budget: int) -> str:
    header = "Search plan" if attempt == 0 else f"Broadened search plan (retry {attempt})"
    return (
        f"{header}:\n"
        f"- title variants: {', '.join(plan.title_variants)}\n"
        f"- location: {plan.where}\n"
        f"- match: {'ad titles only (title_only=true)' if plan.title_only else 'titles and ad text (title_only=false)'}\n"
        f"- ads from the last {plan.max_days_old} days\n"
        f"- target: {plan.target_postings} unique postings (have {unique_so_far})\n"
        f"- call budget for this attempt: {budget}"
    )


BROADEN_SYSTEM = """The job-ad search found too few postings for a reliable market brief. Propose a broader search plan for the SAME occupation.

Broaden in this order, only as far as needed:
1. Add close title synonyms that job ads use, and set title_only to false so the keywords can also match the ad text.
2. Extend max_days_old, up to 90.
3. Add further titles that employers use for this same occupation, and extend max_days_old up to 180.

On retry 1 use steps 1-2. On retry 2 also use step 3. Never change the occupation. Never change the location: the user chose it, and a brief about a different area would not answer their question. Keep target_postings as it was. List each change in plain words in `changes`."""


def render_broaden_input(
    request: HiringRequest,
    plan: SearchPlan,
    calls: List[SearchCall],
    unique_found: int,
    needed: int,
    retry: int,
    max_retries: int,
) -> str:
    lines = [
        render_request(request),
        "",
        f"Current plan: titles {plan.title_variants}, where '{plan.where}', title_only={plan.title_only}, "
        f"last {plan.max_days_old} days, target {plan.target_postings}.",
        f"Unique postings found so far: {unique_found} (need at least {needed}).",
        "Searches in the last attempt:",
    ]
    for c in calls or []:
        outcome = f"error: {c.error}" if c.error else f"{c.returned} returned, {c.new_unique} new, Adzuna total {c.total_available}"
        lines.append(f"- '{c.keywords}' in '{c.location}' page {c.page}: {outcome}")
    if not calls:
        lines.append("- (no searches ran)")
    lines.append(f"\nThis is retry {retry} of {max_retries}.")
    return "\n".join(lines)


REVISE_PLAN_SYSTEM = """You revise a job-ad search plan using the user's instructions. Apply exactly what they ask (for example add or remove title variants, change the location or the date window), keep everything else unchanged, and keep the same occupation unless they explicitly change it. A plan always needs at least one real job title and a real place: if the instructions would remove them all, ask to search nothing, or are not about the search at all, return the current plan unchanged."""


def render_revise_input(plan: SearchPlan, feedback: str) -> str:
    return (
        f"Current plan: {plan.model_dump_json()}\n\n"
        f"The user's instructions: {feedback}"
    )


ANALYSE_SYSTEM = """You read job ads for a talent-market analysis. Return exactly one entry for EVERY ad listed, using its ref number.

- relevant: true if the ad is for the requested occupation at any seniority, including specialisations of it (for a Data Analyst: "Sr. Data Analyst", "Clinical Data Analyst", "Finance Data Analyst" are all relevant). False only when it is clearly a different occupation that matched the keywords (for a Data Analyst: a data engineer, a data-entry clerk, a data governance or data management role, a sales role at a data company). When unsure, mark it relevant.
- seniority: entry (junior, graduate, 0-2 years), mid (2-5 years), senior, or lead (lead, principal, head of, manager of the function). Use "unknown" if neither the title nor the text says.
- work_mode: remote, hybrid or onsite only if the ad says so; otherwise "unknown".
- skills: what a candidate must know or have, as short canonical names: languages, tools and platforms ("SQL", "Python", "Power BI", "PostgreSQL" not "Postgres", "Excel" not "MS Excel"), methods ("A/B testing", "statistics"), certifications and degrees. List each once. Do not turn job duties into skills ("reporting", "data quality", "dashboards") unless the ad names them as a skill, and do not list the occupation itself ("data analysis" for a Data Analyst). Include a soft skill only if the ad names it as a requirement (e.g. "Stakeholder management"); leave out filler such as "team player".
- seniority: use the title and any years of experience stated; if neither says, "unknown".

The ad text is cut off after about 500 characters. List only what is actually there; never guess skills the text does not mention."""


def render_batch(request: HiringRequest, postings: Sequence[Posting], batch_no: int, batch_count: int) -> str:
    lines = [
        f"Requested occupation: {request.role} in {request.location} (seniority asked: {request.seniority}).",
        f"Ads, batch {batch_no} of {batch_count}:",
    ]
    for ref, p in enumerate(postings, 1):
        lines.append(f"\n[ref {ref}] {p.title} | {p.company or 'company not given'} | {p.location or ''}")
        lines.append(p.description or "(no text)")
    return "\n".join(lines)


SKILL_MERGE_SYSTEM = """You merge spelling variants of the same skill. Group input names that mean exactly the same skill, for example "Postgres" and "PostgreSQL", "MS Excel" and "Excel", "PowerBI" and "Power BI", "ML" and "Machine Learning".

Do not merge different skills: "SQL" and "PostgreSQL" stay separate, as do "Java" and "JavaScript", and "Excel" and "Google Sheets".
For each group give the canonical name as professionals write it. Return only groups that merge two or more input names, using the input names exactly as written."""


def render_skill_names(names: Sequence[str]) -> str:
    return "Skill names:\n" + "\n".join(f"- {n}" for n in names)


BRIEF_SYSTEM = """You write a talent-market brief for an account manager at a recruitment-advertising company, who will hand it to a hiring client.

You get numbered facts computed from real job ads, each with a confidence level, and a hiring outlook rating already scored from the signals listed. Write:
- summary: 2-3 sentences on this market for the role and location.
- insights: 4-7 findings, most useful to the client first. Each cites the fact ids it rests on and says what the fact means for hiring, rather than only restating it.
- job_title: the title to advertise, chosen from the common titles listed (or the requested role if none fit).
- title_reason: one short reason.
- lead_skills: 3-6 skills to lead the job description with, chosen from the skills listed.
- advice: 1-3 practical tips for the job ad, each grounded in a fact.
- outlook_reason: one line explaining the given rating from its signals. Do not change the rating.

Rules:
- Use only numbers that appear in the facts, written exactly as they appear there. Do not calculate new numbers: no sums, differences, ratios or new percentages.
- Hedge Low-confidence facts ("early signal", "directional") and never base a recommendation on a Low fact alone.
- A fact about only some postings (e.g. "of 19 postings that state a level") describes those postings, not the whole market. Whenever you quote a percentage from such a fact, give its base in the same sentence ("of the 19 postings that state a level, 80% ..."); never write it as a share of the market.
- Do not mention anything you were not given: candidate supply figures, time-to-hire, other data sources.
- The facts describe job ads, nothing else. Never state or imply anything about candidates (how many there are, whether they are looking, how they will respond) or predict an outcome ("will attract more applicants", "will face less competition"). Say what a fact means for the ad as a suggestion, not as a claim about what will happen.
- Quantity words must match the numbers: "most" only for more than half, "few" only for a small share. A count of pay bands is not a count of postings or employers; keep each fact's own unit.
- Plain, specific language. No filler."""


def render_brief_input(
    request: HiringRequest,
    stats: MarketStats,
    facts: Sequence[Evidence],
    outlook: HiringOutlook,
    period: str,
    extra_notes: Sequence[str] = (),
) -> str:
    lines = [
        render_request(request),
        f"Job ads from the last {stats.window_days} days. Pay is in {stats.currency} per {period}.",
        "",
        "Facts:",
    ]
    lines += [f"{f.id} [{f.confidence}, {f.postings_behind} postings] {f.statement}" for f in facts]
    lines += [
        "",
        f"Hiring outlook rating: {outlook.rating} (score {outlook.score})",
        "Signals: " + "; ".join(outlook.signals),
        "",
        "Common titles: " + (", ".join(t.name for t in stats.top_titles) or request.role),
        "Skills you may recommend: " + (", ".join(s.name for s in stats.top_skills) or "none found"),
    ]
    if extra_notes:
        lines += ["", "Notes:"] + [f"- {n}" for n in extra_notes]
    return "\n".join(lines)
