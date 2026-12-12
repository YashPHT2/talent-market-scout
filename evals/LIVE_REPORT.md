# Evaluation report

Generated 2026-12-12 19:10 UTC by `python -m evals`.

- **Agent model:** anthropic/claude-haiku-5.5
- **Judge model:** openai/gpt-6-luna
- **Ragas version:** 0.4.4
- **Adzuna calls made:** 27 (live suite)
- **Result:** all gates passed

## Scores

| Metric | Score | Gate | Status | Baseline |
|---|---|---|---|---|
| Run finished with a brief | 1.00 | 1.00 | pass | 1.00 (+0.00) |
| Paused and found data as expected | 1.00 | 1.00 | pass | 1.00 (+0.00) |
| Exact checks passed | 1.00 | 1.00 | pass | 1.00 (+0.00) |
| Faithfulness of the prose (Ragas, judged) | 0.85 | 0.80 | pass | 0.93 (-0.07) |
| Searches follow the plan (Ragas ToolCallF1) | 1.00 | 0.80 | pass | 1.00 (+0.00) |
| Skills in the brief are named in their ad | 1.00 | 0.99 | pass | 1.00 (+0.00) |

## Full runs (20 scenarios)

| Scenario | Request | Fetched | Relevant | Broadened | Outlook | Exact checks | Faithfulness | Plan F1 | Skills grounded | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|
| au-nurse | Registered Nurse, Sydney | 130 | 112 | 0 | Competitive | 10/10 | 0.84 | 1.00 | 48/48 | 24.9 |
| ca-currency-named | Marketing Manager, Toronto, pay in CAD | 102 | 55 | 0 | Competitive | 10/10 | 0.90 | 1.00 | 16/16 | 19.6 |
| de-german-ads | Software Engineer, Berlin | 126 | 125 | 0 | Competitive | 10/10 | 0.82 | 1.00 | 109/109 | 29.0 |
| fr-french-request | Comptable, Lyon | 139 | 125 | 0 | Hard to fill | 10/10 | 0.91 | 1.00 | 27/27 | 26.2 |
| gb-hourly-pay | Care Assistant, Manchester | 99 | 70 | 0 | Competitive | 10/10 | 0.88 | 1.00 | 26/26 | 22.7 |
| gb-large-volume-plan-edit | Software Engineer, London | 233 | 215 | 0 | Hard to fill | 10/10 | 0.90 | 1.00 | 249/249 | 37.6 |
| gb-niche-role | Glassblower, Leeds | 2 | 0 | 2 | Insufficient data | 10/10 | n/a | n/a | n/a | 25.7 |
| gb-senior-remote | Senior Python Developer, London, remote | 60 | 39 | 0 | Competitive | 10/10 | 0.76 | 1.00 | 110/110 | 22.1 |
| gb-small-town | Data Analyst, Inverness | 127 | 28 | 2 | Favourable | 10/10 | 0.86 | n/a | 19/19 | 49.7 |
| in-monthly-pay | Sales Executive, Mumbai, monthly pay | 66 | 61 | 0 | Competitive | 10/10 | 0.83 | 1.00 | 21/21 | 22.9 |
| mx-spanish-request | Ingeniero de Software, Ciudad de México | 47 | 46 | 0 | Competitive | 10/10 | 0.78 | 1.00 | 27/27 | 19.2 |
| ng-unsupported-no-answer | Accountant, Lagos | 0 | 0 | 0 | Insufficient data | 10/10 | n/a | n/a | n/a | 3.3 |
| ng-unsupported-then-switch | Accountant, Lagos | 143 | 141 | 0 | Competitive | 10/10 | 0.84 | 1.00 | 105/105 | 29.7 |
| nl-hybrid-filter | UX Designer, Amsterdam, hybrid | 56 | 9 | 2 | Competitive | 10/10 | 0.93 | n/a | 6/6 | 51.0 |
| nz-trade | Electrician, Auckland | 119 | 31 | 1 | Competitive | 10/10 | 0.84 | n/a | 25/25 | 35.6 |
| sg-product-manager | Product Manager, Singapore | 144 | 116 | 0 | Hard to fill | 10/10 | 1.00 | 1.00 | 55/55 | 28.7 |
| us-hourly-pay | Warehouse Associate, Houston | 60 | 56 | 0 | Favourable | 10/10 | 0.89 | 1.00 | 6/6 | 23.3 |
| us-junior-filter | Junior Accountant, Chicago | 101 | 46 | 0 | Competitive | 10/10 | 0.79 | 1.00 | 17/17 | 22.1 |
| us-vague-then-vague-answers | Engineer, Texas | 140 | 136 | 0 | Hard to fill | 10/10 | 0.75 | 1.00 | 92/92 | 32.7 |
| us-whole-state-on-purpose | Registered Nurse, anywhere in Texas | 158 | 157 | 0 | Hard to fill | 10/10 | 0.85 | 1.00 | 2/2 | 27.5 |

## Findings

- **us-vague-then-vague-answers** unsupported statement: A hiring advertisement would compete with a broad range of roles rather than a few large postings. (The context provides counts of postings and employers but does not state how an individual advertisement would compete or characterize the range of roles that way.)
- **us-vague-then-vague-answers** unsupported statement: Oracle Corporation and Elastic together account for only a small share of the postings. (Their combined 28 postings are about 21% of the 136 total, but the context does not characterize that share as small.)
- **us-vague-then-vague-answers** unsupported statement: Competing advertisements are fresh. (The context reports the age distribution, but does not characterize the advertisements as fresh.)
- **us-vague-then-vague-answers** unsupported statement: A prompt publication date can keep a hiring advertisement visible. (The context gives no information about publication dates affecting advertisement visibility.)
- **us-vague-then-vague-answers** unsupported statement: A mid-level advertisement would represent a small share of the market. (The context reports that 6% of level-specified postings are mid-level, but does not make this claim about an individual advertisement or define it as a small share of the market.)
- **us-vague-then-vague-answers** unsupported statement: The job level should appear clearly in the advertisement title and requirements. (This is a recommendation not stated or directly implied by the context.)
- **us-vague-then-vague-answers** unsupported statement: Employer-stated pay provides a directional benchmark. (The context reports employer-listed pay figures and their confidence, but does not describe them as a directional benchmark.)
- **us-vague-then-vague-answers** unsupported statement: C++, Java, Linux, Python, C, and Elasticsearch should appear prominently in the requirements. (The context reports skill frequencies but does not recommend how requirements should be written.)
- **us-vague-then-vague-answers** unsupported statement: The work-arrangement signal has low confidence. (The context assigns medium confidence to the work-arrangement figures, not low confidence.)
- **us-vague-then-vague-answers** unsupported statement: The work-mode mix should be treated as early and directional. (The context labels the work-arrangement information as medium confidence because only 22 postings state an arrangement, but does not say it should be treated as early and directional.)
- **gb-small-town** unsupported statement: A single advertisement competes with a broad set of roles rather than a few large recruiters. (The context gives employer counts and posting shares, but does not establish how a single advertisement competes or characterize the set of roles in this way.)
- **gb-small-town** unsupported statement: Recent activity is steady. (The context gives the share posted in the last week and the median posting age, but does not characterize recent activity as steady.)
- **gb-small-town** unsupported statement: Steady recent activity suggests active hiring rather than stalled hiring. (The context does not say that recent activity is steady or that it indicates active rather than stalled hiring.)
- **gb-small-town** unsupported statement: A published salary range would stand out in the market. (The context shows that relatively few postings state an employer salary, but it does not state that a published salary range would stand out.)
- **gb-small-town** unsupported statement: The level mix should be checked against the advertisement before fixing a seniority. (The context provides level figures and a confidence caveat but does not recommend checking individual advertisements before fixing a seniority.)
- **gb-senior-remote** unsupported statement: Hiring is concentrated in finance. (The context names employers but does not state their industries or say that hiring is concentrated in finance.)
- **gb-senior-remote** unsupported statement: The London Python developer market is busy and fresh, with 39 relevant postings from 25 different employers. (The counts of 39 postings and 25 employers are stated, but the context does not establish that the market is busy; that description lacks a benchmark.)
- **gb-senior-remote** unsupported statement: A not-yet-live Python Developer job needs specific details about the technology stack and team to stand out among similar roles. (The context provides no advice about a not-yet-live job or what details it needs to stand out.)
- **gb-senior-remote** unsupported statement: The salary figures provide an early signal from a small sample. (The figures are based on only 8 employer pay bands, but the context does not characterize them as an early signal.)
- **gb-senior-remote** unsupported statement: The salary figures should be treated as directional. (The context notes medium confidence and a small, widely spread sample, but does not state that the figures should be treated as directional.)
- **gb-senior-remote** unsupported statement: C++, SQL, and AWS can be listed as secondary skills. (The context gives their occurrence rates but does not recommend listing them as secondary skills.)
- **gb-senior-remote** unsupported statement: The senior-or-lead finding supports senior positioning but should not serve as the sole basis for senior positioning. (The context reports a low-confidence senior-or-lead finding but does not make this positioning recommendation.)
- **gb-senior-remote** unsupported statement: The Senior Python Developer title matches employer advertising more closely than the Python Developer title. (Although Senior Python Developer appears more often than Python Developer, the context does not compare how closely either title matches employer advertising.)
- **au-nurse** unsupported statement: New ads join a steady flow of listings. (The context gives recent-posting counts and a median age, but does not establish that listings arrive at a steady rate.)
- **au-nurse** unsupported statement: Competing with the top five employers on pay and benefits matters more than competing with the wider field. (The context gives employer posting shares and salary information but does not compare the importance of competing on pay and benefits.)
- **au-nurse** unsupported statement: The salary figure covers permanent-style ads only. (The context excludes hourly contract rates but does not say that all remaining ads are permanent-style.)
- **au-nurse** unsupported statement: The title alone is less specific. (The context lists job titles and their counts but does not compare their specificity.)
- **au-nurse** unsupported statement: Specialty terms may help candidates find the role. (The context does not state whether using specialty terms helps candidates find roles.)
- **ng-unsupported-then-switch** unsupported statement: The market received a Competitive rating with a score of 3 based on high ad volume. (The context gives a Competitive score of 3 and says the ad-volume signal is about 1,713 matching ads per 30 days, but it does not explicitly characterize the volume as high or say this alone determined the rating.)
- **ng-unsupported-then-switch** unsupported statement: The posting data indicates steady new demand rather than a single burst. (The context gives recent-posting counts and a median age but does not establish whether demand was steady or occurred in a single burst.)
- **ng-unsupported-then-switch** unsupported statement: A large share of posting volume comes from a few recruiters and firms. (The context says the top five employers account for 43% of postings, but it does not identify them as recruiters or characterize the share as large.)
- **ng-unsupported-then-switch** unsupported statement: Employers are mostly seeking experienced accountants. (Although most of the postings that state a level are senior or lead, only 29% of analysed postings state a level, so the context does not establish this for employers overall.)
- **ng-unsupported-then-switch** unsupported statement: A junior advertisement may be less aligned with current demand. (The context reports level shares but does not assess how well a junior advertisement aligns with demand.)
- **ng-unsupported-then-switch** unsupported statement: The R480k annual median should not anchor an offer. (The context labels the salary figure low confidence but does not give advice about using it to set an offer.)
- **ca-currency-named** unsupported statement: Toronto has a steady flow of Marketing Manager postings. (The context reports postings over the last 30 days, but does not establish that the flow is steady.)
- **ca-currency-named** unsupported statement: The median salary among the 12 postings with salary information is C$112,000 per year. (The median is reported for 12 distinct employer pay bands, not specifically as a median across the 12 postings with salary information.)
- **ca-currency-named** unsupported statement: The small subset of level information should be checked before seniority is set. (The context notes limited level data but does not recommend checking it before setting seniority.)
- **ca-currency-named** unsupported statement: The market is refreshing steadily. (The context gives recent-posting counts and a median age, but does not establish that postings are refreshing steadily.)
- **de-german-ads** unsupported statement: Most employers advertise jobs without stating a salary. (The context gives salary information by posting, not by employer, so it does not establish that most employers omit salary.)
- **de-german-ads** unsupported statement: Employers need to state pay expectations in each job ad. (The context reports which postings state a salary but does not say employers are required to state pay expectations.)
- **de-german-ads** unsupported statement: The Competitive rating reflects high ad volume, with about 138 matching ads per 30 days. (The context says ad volume of about 138 matching ads per 30 days is a signal contributing to the rating, but it does not characterize that volume as high.)
- **de-german-ads** unsupported statement: A client faces many direct competitors seeking the same profiles. (The context gives the number of hiring employers but does not establish that they are direct competitors seeking the same profiles as a particular client.)
- **de-german-ads** unsupported statement: Fourteen postings include employer-listed salary ranges. (The context refers to 14 employer pay bands with distinct employer and salary ranges, counting repeated ranges once; it does not say that these are 14 postings.)
- **de-german-ads** unsupported statement: The market is moving quickly. (The posting-age figures are reported, but the context does not directly characterize the market as moving quickly.)
- **de-german-ads** unsupported statement: A prompt listing fits the current market pace. (The context provides posting-age statistics but does not recommend or establish that a prompt listing would fit the market pace.)
- **fr-french-request** unsupported statement: A small number of large recruiters established much of the local benchmark. (The context reports posting counts by employer but does not say these employers established a local benchmark.)
- **fr-french-request** unsupported statement: The prevalence of junior collaborator titles aligned with the entry-level profile. (The context separately reports junior collaborator titles and a majority entry-level share, but does not directly connect the titles to the stated levels.)
- **fr-french-request** unsupported statement: Pennylane and general ERP experience were the most concrete tool requirements in the market. (The context lists Pennylane and ERP among the requested skills, but does not characterize them as the most concrete tool requirements.)
- **mx-spanish-request** unsupported statement: The market had 46 matching ads per 30 days. (The context reports 46 relevant postings but says Adzuna reports 47 ads matching the lead title search.)
- **mx-spanish-request** unsupported statement: A senior-leaning ad matches the area where hiring demand is concentrated. (The context reports a senior-and-lead skew, but does not state that a particular ad would match or where demand is concentrated.)
- **mx-spanish-request** unsupported statement: The client will compete with many employers for the same profiles. (The context reports many employers hiring, but does not establish that a particular client will compete with them for the same profiles.)
- **mx-spanish-request** unsupported statement: The early pay signal is directional only and should not anchor the offer range. (The context labels the pay statistic low confidence due to the small sample, but does not advise against anchoring an offer range.)
- **mx-spanish-request** unsupported statement: Leading with the core technology stack gives an ad the strongest match to employer requests. (The context lists requested skills but does not say that leading with a technology stack produces the strongest match.)
- **mx-spanish-request** unsupported statement: Demand is steady rather than concentrated in a short burst. (The context gives recent posting counts and a median age but does not characterize demand as steady or rule out a short burst.)
- **mx-spanish-request** unsupported statement: A posting made now will appear alongside many current ads. (The context reports some recent ads but does not establish how many ads would appear alongside a posting made now.)
- **mx-spanish-request** unsupported statement: Job titles vary widely across employers. (The context lists several distinct common job titles, but does not establish how those titles vary across employers.)
- **us-hourly-pay** unsupported statement: A new advertisement will compete with many employers for the same candidates. (The context reports many employers, but it does not establish that they are competing for the same candidates.)
- **us-hourly-pay** unsupported statement: A clear title and a pay line matter. (The context gives job-title and pay information but does not state that a clear title or pay line matters.)
- **us-hourly-pay** unsupported statement: Hiring is ongoing rather than backlogged. (The context provides posting and hiring-outlook data but does not say whether hiring is backlogged.)
- **us-hourly-pay** unsupported statement: An advertisement should be pitched at entry level unless the role requires more experience. (The context reports the entry-level share but does not make this recommendation.)
- **gb-hourly-pay** unsupported statement: Demand for care roles in Manchester is steady rather than concentrated. (The context gives posting and employer counts, but does not establish that demand is steady over time.)
- **gb-hourly-pay** unsupported statement: About 74 matching advertisements per 30 days and 46 employers advertising 70 postings indicate strong demand from many employers. (The figures support that many employers are advertising, but the context does not characterize the demand as strong; it describes the outlook as Competitive.)
- **gb-hourly-pay** unsupported statement: The title and opening lines of a new advertisement need to stand out. (The context provides listing counts but does not say what a new advertisement needs in order to stand out.)
- **gb-hourly-pay** unsupported statement: An advertisement without a salary would stand out negatively. (The context reports how many ads include salary information but does not establish how applicants would react to an ad without a salary.)
- **in-monthly-pay** unsupported statement: A Sales Executive advertisement will appear alongside many similar listings. (The context reports many matching ads, but does not establish where or alongside what a particular advertisement will appear.)
- **in-monthly-pay** unsupported statement: A clear title and a concrete role description can help a Sales Executive advertisement stand out. (The context provides market statistics but does not state whether a clear title or concrete description helps an advertisement stand out.)
- **in-monthly-pay** unsupported statement: A prompt advertisement is more likely to be seen while the market is active. (The context does not establish that posting promptly makes an advertisement more likely to be seen.)
- **in-monthly-pay** unsupported statement: The salary range provides a useful reference. (The context reports salary statistics but does not assess whether they provide a useful reference.)
- **in-monthly-pay** unsupported statement: A Sales Executive advertisement should target the required level. (The context reports the level distribution but does not make a recommendation about how an advertisement should target a level.)
- **in-monthly-pay** unsupported statement: A Sales Executive advertisement should avoid mixing seniority levels in one listing. (The context contains no recommendation about whether a listing should mix seniority levels.)
- **in-monthly-pay** unsupported statement: The listed skills represent the most common requests rather than a firm set of requirements. (The context identifies the most requested skills but does not say whether they are firm requirements.)
- **sg-product-manager** the agent cut its own text (5 findings kept): Removed after fact check: insight 4: quotes 88% from F8, which covers only the 8 postings that state it; say so, for example 'of the 8 postings that state it'
- **sg-product-manager** the agent cut its own text (5 findings kept): Removed after fact check: insight 6: quotes 88% from F7, which covers only the 25 postings that state it; say so, for example 'of the 25 postings that state it'
- **us-junior-filter** unsupported statement: The salary band was well defined among postings that disclosed salary information. (The context provides a median and middle-50% range for 19 employer pay bands, but does not characterize the salary band as well defined.)
- **us-junior-filter** unsupported statement: The Competitive rating reflected high advertising volume, with about 111 matching advertisements per 30 days. (The context says ad volume was about 111 matching ads per 30 days and contributed a signal, but does not characterize that volume as high.)
- **us-junior-filter** unsupported statement: A new job advertisement would compete with many similar listings. (The context reports many Junior Accountant postings and a Competitive rating, but it does not directly state how a new advertisement would compete or that the listings are similar.)
- **us-junior-filter** unsupported statement: The market was changing. (The context gives posting recency figures but does not state that the market was changing.)
- **us-junior-filter** unsupported statement: Listings still open after two weeks may need a refreshed title or pay details to stand out. (The context does not discuss listings remaining open after two weeks or recommend refreshing titles or pay details.)
- **us-junior-filter** unsupported statement: A salary range within the $68,000 to $89,000 band would align the advertisement with the market. (The context reports that band but does not recommend a salary range for an advertisement.)
- **us-junior-filter** unsupported statement: The entry-level finding supports labeling the role as entry level in the advertisement. (The context reports the entry-level finding but does not recommend how to label an advertisement.)
- **us-junior-filter** unsupported statement: A hybrid option most closely matches current listings. (Hybrid is the most common arrangement among the listings with stated arrangements, but the context does not recommend a hybrid option.)
- **nz-trade** unsupported statement: One recruiter largely shapes the Auckland electrician job market. (The context identifies HAYS as an employer with 14 postings, but does not describe it as a recruiter or state that it shapes the market.)
- **nz-trade** unsupported statement: The client should choose a pay range rather than match the market. (The context provides salary data but does not make this recommendation or mention a client.)
- **nz-trade** unsupported statement: Refrigeration, street lighting, and traffic signal systems are the most requested skills after general electrical work. (The context lists these skills among the most requested, but it does not identify general electrical work as a skill or establish that these come after it.)
- **nz-trade** unsupported statement: Most Auckland electrician advertisements are for entry-level roles, but the sample is small. (The context says all five postings that state a level are entry-level, but does not establish that most advertisements overall are entry-level.)
- **nz-trade** unsupported statement: Auckland electrician advertisements are fresh. (The context gives the age of postings but does not characterize them as fresh; only 4 of 31 were posted in the last seven days and the median is 14 days old.)
- **nz-trade** unsupported statement: The Auckland electrician job market is moving steadily. (The context provides posting counts and ages but does not describe the market as moving steadily or give a trend over time.)
- **us-whole-state-on-purpose** unsupported statement: Fifty-four percent of the matching ads were posted in the last 7 days. (The 54% figure applies to the 157 relevant postings, not to all 6,081 matching ads.)
- **us-whole-state-on-purpose** unsupported statement: Frequent ad refreshes suggest ongoing demand rather than a single batch of postings. (The context gives the age and recency of postings but does not discuss ad refreshes or whether postings represent a single batch.)
- **us-whole-state-on-purpose** unsupported statement: Organizations competing with Ascension and CHRISTUS Health for candidate attention need to give candidates a clear reason to choose the organization. (The context gives employer posting counts but does not provide recommendations about candidate attention or recruiting strategy.)
- **us-whole-state-on-purpose** unsupported statement: The titles RN - ICU and RN Med Surg each appear in 4 postings. (The context lists Registered Nurse - ICU and Registered Nurse Med Surg at 4 postings each, but does not give the exact titles as RN - ICU and RN Med Surg.)
- **us-whole-state-on-purpose** unsupported statement: The generic RN title appears in 36 postings under the most common labels. (The context lists the combined label "RN, Registered Nurse" at 36, but does not establish that this is a generic RN title alone.)
- **nl-hybrid-filter** unsupported statement: Every fact in the hiring-market analysis has low confidence. (The context labels the reported metrics as low confidence, but does not establish that every fact in the analysis has low confidence.)
- **nl-hybrid-filter** unsupported statement: The hiring-company pool is spread thin. (The context lists 7 employers and their posting counts, but does not directly characterize the hiring-company pool as spread thin.)
- **gb-large-volume-plan-edit** the agent cut its own text (5 findings kept): Removed after fact check: insight 5: quotes 15% from F8, which covers only the 126 postings that state it; say so, for example 'of the 126 postings that state it'
- **gb-large-volume-plan-edit** unsupported statement: Most London employers are hiring above entry level. (The seniority breakdown describes postings that state a level, not employers, so it does not establish what most employers are hiring for.)
- **gb-large-volume-plan-edit** unsupported statement: Demand is current and steady. (The recent posting figures support that demand is current, but the context does not establish that demand is steady over time.)
- **gb-large-volume-plan-edit** unsupported statement: An ad posted now will be part of a fresh flow of listings. (The context reports recent postings but does not establish that an ad posted now will be part of a continuing fresh flow of listings.)
