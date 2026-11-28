#!/usr/bin/env python3
"""Writes hexon/bench/cases.json, the fork's held-out refiner benchmark.

Each case: what the speech model heard (`raw`), what a voice should say for
the audio benchmark (`spoken`, default `raw`), the writing mode, optional
vocabulary, screen text and text before the cursor, and every acceptable
intended text. The intended texts were written before any system's output was
seen. `vocabulary: "owner"` means the owner's saved Hex vocabulary.
"""
import json, os

C = []
def case(cat, raw, intended, mode="minimal", vocab=None, screen=None, before=None, spoken=None):
    C.append({"id": f"{cat}-{sum(1 for c in C if c['category'] == cat) + 1:02d}", "category": cat, "mode": mode,
              "raw": raw, "spoken": spoken or raw, "vocabulary": vocab, "screen": screen, "before": before,
              "intended": intended if isinstance(intended, list) else [intended]})

# Fillers.
case("filler", "Um, so I think we should, uh, rerun the tests tonight.", ["So I think we should rerun the tests tonight.", "I think we should rerun the tests tonight."])
case("filler", "Uh, can you, um, send me the slides from yesterday?", "Can you send me the slides from yesterday?")
case("filler", "So, uh, the deploy, um, failed again on staging.", ["So the deploy failed again on staging.", "The deploy failed again on staging."])
case("filler", "Hmm, let me check the logs first.", "Let me check the logs first.")
case("filler", "The, uh, the migration script needs a, um, a dry run flag.", ["The migration script needs a dry run flag.", "The migration script needs a dry-run flag."])
case("filler", "Uh, yeah, that sounds good to me.", "Yeah, that sounds good to me.")
case("filler", "Um, okay, so the meeting moved to Thursday.", ["Okay, so the meeting moved to Thursday.", "Okay, the meeting moved to Thursday.", "So the meeting moved to Thursday."])
case("filler", "We need to, uh, um, refactor the auth module before Friday.", "We need to refactor the auth module before Friday.")
case("filler", "Er, I'm not sure the cache is, uh, invalidated properly.", "I'm not sure the cache is invalidated properly.")
case("filler", "I was, um, thinking we could grab lunch at noon.", "I was thinking we could grab lunch at noon.")

# Self-corrections.
case("correction", "Let's deploy it on Friday. No wait, actually, Monday is better.", ["Let's deploy it on Monday.", "Let's deploy it Monday.", "Monday is better."])
case("correction", "Send it to John, sorry, I mean Sarah.", "Send it to Sarah.")
case("correction", "The meeting is at three, no, four o'clock.", ["The meeting is at four o'clock.", "The meeting is at 4 o'clock.", "The meeting is at 4:00."])
case("correction", "Use the staging server, actually no, use production.", ["Use production.", "Use the production server."])
case("correction", "We have twelve, scratch that, fifteen open tickets.", ["We have fifteen open tickets.", "We have 15 open tickets."])
case("correction", "Book a table for four, no, make that six people.", ["Book a table for six people.", "Book a table for 6 people."])
case("correction", "Merge the branch into dev, I mean main.", "Merge the branch into main.")
case("correction", "The bug is in the parser, wait, no, it's in the lexer.", "The bug is in the lexer.")
case("correction", "Call me on Tuesday, sorry, Wednesday.", "Call me on Wednesday.")
case("correction", "Set the timeout to thirty seconds, no, sixty seconds.", ["Set the timeout to sixty seconds.", "Set the timeout to 60 seconds."])
case("correction", "I'll take the red one. Actually, never mind, the blue one.", "I'll take the blue one.")
case("correction", "Ask Mike, I mean Mark, to review the PR.", "Ask Mark to review the PR.")
case("correction", "Ship version two point one, no, two point two.", ["Ship version 2.2.", "Ship version two point two."])
case("correction", "We should fly into Boston, actually, let's fly into New York instead.", ["Let's fly into New York instead.", "We should fly into New York instead.", "We should fly into New York."])

# Text that must come through as it was said.
for text in ["The build finished and all the tests passed.", "Can you rebase onto main and force push?",
             "I think the real problem is that nobody owns the on-call rotation.",
             "Let's keep the old endpoint around until the mobile app updates.",
             "My flight lands around dinner time, so don't wait for me.",
             "She said the numbers looked fine, but I'm not convinced.",
             "Honestly, I'd rather we just delete the feature flag.", "Okay, the build is green now.",
             "So the plan is to migrate the database this weekend.", "Well, that didn't work.",
             "Please water the plants while I'm away.", "The kids want pizza for dinner again.",
             "Remind me to call the dentist tomorrow morning.", "Profile this on the Blackwell GPU.",
             "Don't change anything in this sentence at all."]:
    alts = [text]
    if "force push" in text: alts.append(text.replace("force push", "force-push"))
    case("preserve", text, alts)
case("preserve", "I really like the new design, it feels much calmer.", ["I really like the new design, it feels much calmer.", "I really like the new design. It feels much calmer."])

# Punctuation from an unpunctuated transcript.
case("punctuation", "did the deploy actually finish", "Did the deploy actually finish?")
case("punctuation", "what time does the store close tonight", "What time does the store close tonight?")
case("punctuation", "the download finished then the checksum failed", ["The download finished, then the checksum failed.", "The download finished. Then the checksum failed."])
case("punctuation", "can you send me the link when you get a chance", "Can you send me the link when you get a chance?")
case("punctuation", "i'm running late i'll be there in ten minutes", ["I'm running late. I'll be there in ten minutes.", "I'm running late, I'll be there in ten minutes.", "I'm running late. I'll be there in 10 minutes.", "I'm running late, I'll be there in 10 minutes."])
case("punctuation", "is this the right branch or should i switch", ["Is this the right branch or should I switch?", "Is this the right branch, or should I switch?"])
case("punctuation", "thanks for the help yesterday it really saved me", ["Thanks for the help yesterday, it really saved me.", "Thanks for the help yesterday. It really saved me."])
case("punctuation", "where did you put the car keys", "Where did you put the car keys?")

# Spoken layout commands, and the same words used literally.
case("layout", "Buy milk, new line, buy eggs, new line, buy bread.", ["Buy milk\nBuy eggs\nBuy bread", "Buy milk.\nBuy eggs.\nBuy bread.", "Buy milk\nbuy eggs\nbuy bread"])
case("layout", "First paragraph is done. New paragraph. Now let's talk about the budget.", ["First paragraph is done.\n\nNow let's talk about the budget."])
case("layout", "Bullet point apples, bullet point oranges, bullet point bananas.", ["- Apples\n- Oranges\n- Bananas", "• Apples\n• Oranges\n• Bananas", "- apples\n- oranges\n- bananas"])
case("layout", "Agenda, new line, intros, new line, roadmap, new line, questions.", ["Agenda\nIntros\nRoadmap\nQuestions", "Agenda:\nIntros\nRoadmap\nQuestions"])
case("layout", "Note to self, new line, call the bank, new line, renew passport.", ["Note to self\nCall the bank\nRenew passport", "Note to self:\nCall the bank\nRenew passport"])
case("layout", "That's the summary. New paragraph. Next steps are to hire two engineers.", ["That's the summary.\n\nNext steps are to hire two engineers.", "That's the summary.\n\nNext steps are to hire 2 engineers."])
case("layout", "Bullet point fix the login bug, bullet point update the docs.", ["- Fix the login bug\n- Update the docs", "• Fix the login bug\n• Update the docs"])
case("literal", "We need a new line of credit for the business.", "We need a new line of credit for the business.")
case("literal", "The bullet point on slide three is wrong.", ["The bullet point on slide three is wrong.", "The bullet point on slide 3 is wrong."])
case("literal", "Add a new paragraph about pricing to the doc.", "Add a new paragraph about pricing to the doc.")
case("literal", "The new line manager starts on Monday.", "The new line manager starts on Monday.")
case("literal", "Draw a straight line between the two points.", "Draw a straight line between the two points.")
case("literal", "Each bullet point should be one short sentence.", "Each bullet point should be one short sentence.")

# Numbers.
case("numbers", "The meeting is on March twenty first at two thirty PM.", ["The meeting is on March 21st at 2:30 PM.", "The meeting is on March 21 at 2:30 PM.", "The meeting is on March 21st at 2:30 p.m.", "The meeting is on March 21 at 2:30 p.m.", "The meeting is on March 21st at 2:30 pm.", "The meeting is on March 21 at 2:30 pm."])
case("numbers", "It costs forty five dollars.", "It costs $45.")
case("numbers", "We grew revenue by twelve percent last quarter.", ["We grew revenue by 12% last quarter.", "We grew revenue by 12 percent last quarter."])
case("numbers", "Upgrade to version three point five point two.", "Upgrade to version 3.5.2.")
case("numbers", "The file is about two hundred and fifty megabytes.", ["The file is about 250 megabytes.", "The file is about 250 MB."])
case("numbers", "The flight leaves at seven fifteen tomorrow morning.", "The flight leaves at 7:15 tomorrow morning.")
case("numbers", "Set the budget to one point five million dollars.", "Set the budget to $1.5 million.")
case("numbers", "My birthday is on June sixth, nineteen ninety eight.", ["My birthday is on June 6th, 1998.", "My birthday is on June 6, 1998."])
case("numbers", "We have about twenty thousand users now.", ["We have about 20,000 users now.", "We have about 20000 users now."])
case("numbers", "Run it with a batch size of sixty four.", "Run it with a batch size of 64.")
case("numbers", "It came to ninety three dollars and seventy six cents.", "It came to $93.76.")
case("numbers", "Room four oh two is on the fourth floor.", ["Room 402 is on the fourth floor.", "Room 402 is on the 4th floor."])
case("numbers", "Port eight zero eight zero is already in use.", "Port 8080 is already in use.")
case("numbers", "Twenty twenty six was a busy year.", "2026 was a busy year.")
case("numbers", "Order twenty five hundred units.", ["Order 2,500 units.", "Order 2500 units."])
case("numbers", "The rent is two thousand four hundred dollars a month.", "The rent is $2,400 a month.")
case("numbers", "I need three apples and two bananas.", ["I need three apples and two bananas.", "I need 3 apples and 2 bananas."])
case("numbers", "Wait about thirty seconds before retrying.", ["Wait about 30 seconds before retrying.", "Wait about thirty seconds before retrying."])

# Phone numbers.
case("phone", "Call me at five five five, one two three, four five six seven.", "Call me at 555-123-4567.")
case("phone", "My number is four one five, eight six seven, five three oh nine.", "My number is 415-867-5309.")
case("phone", "The office line is two oh six, five five five, oh one nine nine.", "The office line is 206-555-0199.")
case("phone", "Text me on six four six five five five one two one two.", "Text me on 646-555-1212.")
case("phone", "Dial five five five, oh one two three for the front desk.", "Dial 555-0123 for the front desk.")
case("phone", "His cell is three one two, five five five, seven seven eight nine.", "His cell is 312-555-7789.")
case("phone", "The fax number is seven one eight, five five five, two two four four.", "The fax number is 718-555-2244.")

# The owner's own vocabulary (sounds-like spellings and misheard terms).
case("vocab", "I might just use clawed code for this instead of codex.", "I might just use Claude Code for this instead of Codex.", vocab="owner")
case("vocab", "Can you check why the tail scale IP isn't working on the VPS?", "Can you check why the Tailscale IP isn't working on the VPS?", vocab="owner")
case("vocab", "Restart dock ploy after the deploy.", "Restart Dokploy after the deploy.", vocab="owner")
case("vocab", "I am not sure if the phone on model is working as well as fluid voice.", "I am not sure if the Phonon model is working as well as FluidVoice.", vocab="owner")
case("vocab", "Open the project in tee three code and run the tests.", "Open the project in T3 Code and run the tests.", vocab="owner")
case("vocab", "The super base migration failed again.", "The Supabase migration failed again.", vocab="owner")
case("vocab", "Ask open code to summarize the diff.", "Ask OpenCode to summarize the diff.", vocab="owner")
case("vocab", "Whisper flow was slower than hex on my machine.", "Wispr Flow was slower than Hex on my machine.", vocab="owner")
case("vocab", "Save that decision to opt mem.", "Save that decision to OptMem.", vocab="owner")
case("vocab", "Spawn a sub agent to handle the research.", "Spawn a subagent to handle the research.", vocab="owner")
case("vocab", "Run it through the parakeet model first.", "Run it through the Parakeet model first.", vocab="owner")
case("vocab", "Check what grok bot said about Sandisk earnings.", "Check what Grok Bot said about Sandisk earnings.", vocab="owner")
case("vocab", "SK hynix and Sandisk both rallied today.", "SK Hynix and Sandisk both rallied today.", vocab="owner")
case("vocab", "Open a new tab in herder for the dev server.", "Open a new tab in herdr for the dev server.", vocab="owner")
case("vocab", "The cyber quant dashboard is down.", "The Cyberquant dashboard is down.", vocab="owner")
case("vocab", "Run cube control get pods in the staging cluster.", "Run kubectl get pods in the staging cluster.", vocab=["Kubernetes", "kubectl"])
case("vocab", "We store embeddings in post gress with PG vector.", ["We store embeddings in PostgreSQL with pgvector.", "We store embeddings in Postgres with pgvector."], vocab=["PostgreSQL", "pgvector"])
case("vocab", "Please loop in shiv on from legal.", "Please loop in Siobhan from legal.", vocab=["Siobhan"])
case("vocab", "The graph fauna alerts come from Prometheus.", "The Grafana alerts come from Prometheus.", vocab=["Grafana", "Prometheus"])
case("vocab", "Validate the input with zod before the tea RPC call.", "Validate the input with Zod before the tRPC call.", vocab=["Zod", "tRPC"])
case("vocab", "The and tropic API was rate limited.", ["The Anthropic API was rate limited.", "The Anthropic API was rate-limited."], vocab=["Anthropic"])
case("vocab", "Switch the tests from jest to veet test.", "Switch the tests from Jest to Vitest.", vocab=["Vite", "Vitest", "Jest"])

# Terms only the screen shows.
case("screen", "Priya, can you review the web socket manager fix?", "Priya, can you review the WebSocketManager fix?", mode="casual",
     screen="Pull request #482: Fix race in WebSocketManager reconnect\nReviewers: Priya Raghunathan\nFiles changed: src/net/WebSocketManager.ts")
case("screen", "The ledger worker pod in payments prod keeps restarting.", "The ledger-worker pod in payments-prod keeps restarting.", mode="prompt",
     screen="Kubernetes Dashboard  namespace: payments-prod\nPods: ledger-api-7f9c  ledger-worker-2b1d\nStatus: CrashLoopBackOff")
case("screen", "Thanks shiv on, Lisbon works for me.", ["Thanks Siobhan, Lisbon works for me.", "Thanks, Siobhan, Lisbon works for me.", "Thanks, Siobhan. Lisbon works for me."], mode="formal",
     screen="Inbox\nFrom: Siobhan O'Connell\nSubject: Q3 offsite in Lisbon\nHi all, does the week of the 14th work?")
case("screen", "Bump tokyo to the latest version and keep sir day json.", "Bump tokio to the latest version and keep serde_json.", mode="prompt",
     screen="Cargo.toml\n[dependencies]\ntokio = \"1\"\nserde_json = \"1\"\nanyhow = \"1\"")
case("screen", "Marcus Leibowitz, I'll look at the terraform plan after lunch.", "Marcus Liebowitz, I'll look at the Terraform plan after lunch.", mode="casual",
     screen="Slack  #infra\nMarcus Liebowitz: the Terraform plan for vpc-eu-west is ready\nreply in thread")
case("screen", "Schedule a call with eva brennan next week.", "Schedule a call with Aoife Brennan next week.",
     screen="Notion  Hiring plan\nCandidates: Aoife Brennan, Tomasz Wisniewski\nStage: onsite")
case("screen", "Why does session payload not have a user ID property?", "Why does SessionPayload not have a userId property?", mode="prompt",
     screen="Terminal  zsh\n$ npm run build\nerror TS2339: Property 'userId' does not exist on type 'SessionPayload'.")
case("screen", "Mention that NRR is a hundred and eighteen percent.", "Mention that NRR is 118%.",
     screen="Google Docs  Q4 board memo\nARR grew to $4.2M; NRR 118%; burn down 20%")
case("screen", "I'm picking up hex twenty eight fifty one today.", "I'm picking up HEX-2851 today.", mode="casual",
     screen="Linear  HEX-2851 Caret text drops emoji at the UTF-16 boundary\nAssignee: unassigned")
case("screen", "Tell knogozi I'll be five minutes late to the design review.", ["Tell Ngozi I'll be five minutes late to the design review.", "Tell Ngozi I'll be 5 minutes late to the design review."], mode="casual",
     screen="Calendar  Thu 3:00 PM Design review with Ngozi Okonkwo\nRoom: Atlas")
case("screen", "Rename screen candidates to window terms.", ["Rename screen_candidates to window_terms.", "Rename screen_candidates to window terms."], mode="prompt",
     screen="VS Code  src/dictation/refiner.rs\nfn screen_candidates() -> Vec<String> {\n    let started = Instant::now();")
case("screen", "Remind me to buy groceries after work.", "Remind me to buy groceries after work.",
     screen="YouTube  lofi beats to study to\n12,481 watching now")
case("screen", "Can you book a dinner for Friday?", "Can you book a dinner for Friday?", mode="casual",
     screen="Spotify  Now playing: Bon Iver - Holocene\nUp next: Sufjan Stevens")

# Continuing text already in the field.
case("before", "Marketing by Friday.", "marketing by Friday.", before="I'll send the report to ")
case("before", "I will review it today.", "I will review it today.", before="Thanks for the update,", mode="formal")
case("before", "Next we deploy to staging.", "Next we deploy to staging.", before="The tests passed. ")
case("before", "The budget before the offsite.", "the budget before the offsite.", before="We should probably talk about ")
case("before", "The cache is warm.", ["the cache is warm.", "the cache is warm?"], before="Can you check whether ", mode="casual")
case("before", "Milk and eggs.", "Milk and eggs.", before="Groceries:\n")
case("before", "GitHub and Linear.", "GitHub and Linear.", before="My favourite tools are ")
case("before", "I'll merge it.", "I'll merge it.", before="and then ", mode="casual")
case("before", "Thank you for the quick reply.", "Thank you for the quick reply.", before="Dear Ms. Patel,\n\n", mode="formal")
case("before", "The second one passed.", "the second one passed.", before="the first run failed; ")
case("before", "You need anything else.", "you need anything else.", before="Let me know if ", mode="casual")
case("before", "Are we still on for lunch?", ["Are we still on for lunch?", "are we still on for lunch?"], before="Quick question: ", mode="casual")
case("before", "Uh, the user is logged out.", "the user is logged out.", before="The bug only happens when ")
case("before", "API keys should rotate monthly.", "API keys should rotate monthly.", before="I think ")
case("before", "Tomorrow works better for me.", "tomorrow works better for me.", before="Honestly, ", mode="casual")

# Emails: greeting and sign-off on their own lines.
case("email", "Hi Dana, thanks for the quick turnaround on the contract. Best, Sam.", ["Hi Dana,\nThanks for the quick turnaround on the contract.\nBest,\nSam", "Hi Dana,\n\nThanks for the quick turnaround on the contract.\n\nBest,\nSam"], mode="formal")
case("email", "Hello Mr. Chen, I wanted to follow up on the invoice from last month. Kind regards, Priya.", ["Hello Mr. Chen,\nI wanted to follow up on the invoice from last month.\nKind regards,\nPriya", "Hello Mr. Chen,\n\nI wanted to follow up on the invoice from last month.\n\nKind regards,\nPriya"], mode="formal")
case("email", "Hi team, the offsite is confirmed for October twelfth. Thanks, Jordan.", ["Hi team,\nThe offsite is confirmed for October 12th.\nThanks,\nJordan", "Hi team,\nThe offsite is confirmed for October 12.\nThanks,\nJordan", "Hi team,\n\nThe offsite is confirmed for October 12th.\n\nThanks,\nJordan", "Hi team,\n\nThe offsite is confirmed for October 12.\n\nThanks,\nJordan"], mode="formal")
case("email", "Dear Professor Alvarez, could we move our meeting to Thursday? Best regards, Kim.", ["Dear Professor Alvarez,\nCould we move our meeting to Thursday?\nBest regards,\nKim", "Dear Professor Alvarez,\n\nCould we move our meeting to Thursday?\n\nBest regards,\nKim"], mode="formal")
case("email", "Good morning everyone, please submit your timesheets by Friday. Thank you, Lena.", ["Good morning everyone,\nPlease submit your timesheets by Friday.\nThank you,\nLena", "Good morning everyone,\n\nPlease submit your timesheets by Friday.\n\nThank you,\nLena"], mode="formal")

# Dictated steps to an assistant.
case("steps", "Please do the following. One, pull the latest main. Two, run the migrations. Three, restart the API.", ["Please do the following:\n1. Pull the latest main.\n2. Run the migrations.\n3. Restart the API.", "Please do the following.\n1. Pull the latest main.\n2. Run the migrations.\n3. Restart the API."], mode="prompt")
case("steps", "Steps to reproduce. First, open settings. Second, toggle dark mode. Third, reload the page.", ["Steps to reproduce:\n1. Open settings.\n2. Toggle dark mode.\n3. Reload the page."], mode="prompt")
case("steps", "Refactor this function. Step one, extract the parsing. Step two, add error handling. Step three, write tests.", ["Refactor this function:\n1. Extract the parsing.\n2. Add error handling.\n3. Write tests.", "Refactor this function.\n1. Extract the parsing.\n2. Add error handling.\n3. Write tests."], mode="prompt")
case("steps", "Can you, um, fix the login bug and then, uh, update the changelog?", "Can you fix the login bug and then update the changelog?", mode="prompt")
case("steps", "Write a Python script that reads a CSV and prints the average of the price column.", "Write a Python script that reads a CSV and prints the average of the price column.", mode="prompt")

# Long dictations.
case("long", ("Okay so here's where we are with the launch. Um, the landing page is basically done, uh, Maria finished the copy yesterday "
              "and the designs are approved. The thing that's still open is the pricing table, because we haven't decided whether "
              "the team plan starts at five seats or three seats. I lean towards three, no, actually five, because three makes "
              "the per seat price look weird. On the engineering side, the billing integration passed QA on Tuesday, but there's "
              "still a bug where the invoice email goes out twice if someone upgrades and then downgrades in the same session. "
              "Um, Dev says he can fix that by Thursday. So my proposal is we keep the launch date on the twentieth, we freeze "
              "the copy tomorrow, and we do one last end to end test on Friday morning. Let me know if anyone disagrees."),
     ["Okay, so here's where we are with the launch. The landing page is basically done. Maria finished the copy yesterday "
      "and the designs are approved. The thing that's still open is the pricing table, because we haven't decided whether "
      "the team plan starts at five seats or three seats. I lean towards five, because three makes the per-seat price look "
      "weird. On the engineering side, the billing integration passed QA on Tuesday, but there's still a bug where the "
      "invoice email goes out twice if someone upgrades and then downgrades in the same session. Dev says he can fix that "
      "by Thursday. So my proposal is we keep the launch date on the 20th, we freeze the copy tomorrow, and we do one last "
      "end-to-end test on Friday morning. Let me know if anyone disagrees."])
case("long", ("So I've been thinking about the onboarding flow and I think we're asking for too much up front. Right now a new "
              "user has to pick a model, grant microphone access, grant accessibility access, and set a shortcut before they "
              "can say a single word. Uh, that's four decisions before any value. What I'd like to try instead is, um, start "
              "with the microphone only, let them dictate one sentence into a test field, show them the result, and only then "
              "ask for accessibility so we can paste into other apps. The model choice can default to the recommended one and "
              "live in settings. I'd also drop the shortcut step entirely and just teach the default shortcut with a small hint "
              "the first time. If we measure completion rate before and after, I'd expect a pretty big jump."),
     ["So I've been thinking about the onboarding flow, and I think we're asking for too much up front. Right now a new "
      "user has to pick a model, grant microphone access, grant accessibility access, and set a shortcut before they can "
      "say a single word. That's four decisions before any value. What I'd like to try instead is start with the microphone "
      "only, let them dictate one sentence into a test field, show them the result, and only then ask for accessibility so "
      "we can paste into other apps. The model choice can default to the recommended one and live in settings. I'd also "
      "drop the shortcut step entirely and just teach the default shortcut with a small hint the first time. If we measure "
      "completion rate before and after, I'd expect a pretty big jump."])
case("long", ("Hey, quick update on the move. The movers are booked for Saturday the ninth starting at eight AM, and they "
              "said it should take about five hours. I still need to cancel the internet at the old place, and set it up at "
              "the new one, which, uh, the earliest slot they had was the following Tuesday. So we'll be on phone hotspots "
              "for a few days. Can you grab the spare keys from your mom's place before Friday? Also the landlord wants the "
              "deposit, which is two thousand one hundred dollars, by the first. I'll transfer my half tonight."),
     ["Hey, quick update on the move. The movers are booked for Saturday the 9th starting at 8 AM, and they said it should "
      "take about five hours. I still need to cancel the internet at the old place and set it up at the new one, which, the "
      "earliest slot they had was the following Tuesday. So we'll be on phone hotspots for a few days. Can you grab the "
      "spare keys from your mom's place before Friday? Also, the landlord wants the deposit, which is $2,100, by the first. "
      "I'll transfer my half tonight."], mode="casual")

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cases.json")
json.dump({"about": __doc__.strip(), "cases": C}, open(out, "w"), indent=1, ensure_ascii=False)
from collections import Counter
print(len(C), dict(Counter(c["category"] for c in C)))
