---
name: diagnostic-reasoning
description: >-
  Find the real cause of a failure before anything is changed, and judge a diagnosis somebody else brought.
  Load before scoping a reported bug, before a fix is started, and before acting on a diagnostic report or a worker's finding.
  Use when a check, a deploy or a test is red, and when the owner says "why did it fall", "it worked before",
  "are you sure", «чому впало», «раніше працювало», «ти впевнена», «досі не полагоджено».
user-invocable: true
metadata:
  internal: true
---

# diagnostic-reasoning

A wrong cause costs more than no cause: the fix lands, the fault stays, and the owner finds it again.
Go through the steps in order. Each has a way it goes wrong, shown below it.

A diagnosis is evidence. It is never permission to change code: the fix still needs the owner's word or a task.

## 1. Look at the right thing

Before any reasoning, prove that you look at the thing that was named: this pull request, this page, this
environment, this version. Say which one, with its URL or id.

Bad:

```
Owner: is the fix for the cart in?
You:   No, the branch has no commits.          ← you looked at an old branch; the fix is in another pull request
```

Good:

```
You: The cart fix is https://github.com/acme/shop/pull/412, branch fix/cart-login, last commit today 14:02.
     It is open, not merged. Production runs 1.8.2, which does not have it.
```

## 2. Start from what the person sees

Not from an error string in a log, and not from your first idea. Write down: what they did, what they expected,
what they got, where (phone or desktop, which page, which account), and whether it happens every time.
Then reproduce it on the same path. If you cannot, say what stopped you and which closest path you used.

Bad:

```
Owner: the loader is broken on the category page
You:   The loader component renders correctly in its test.     ← the test is not what the owner looks at
```

Good:

```
You: I opened /face-care on a 390 px screen with a slow network. The page jumps to the top after the products
     load, and the loader never shows. That is what you see. It happens every time; on desktop it does not.
```

## 3. Three different facts

Never fold them into one word like «the bug».

| | what it is | example |
|---|---|---|
| **trigger** | the event that starts the fault | the buyer logs in with items in the cart |
| **mask** | a state that hides or exposes it, and is not its cause | it shows only when the session cookie is older than a day |
| **symptom** | what somebody can see | the cart is empty after login |

The mask is where most wrong diagnoses come from. A classic one is the environment:

```
31 browser tests of a pull request fail. 27 of them fail on «connection refused».
Bad:   «The pull request breaks 31 tests.»
Good:  «27 failures are not about the code: the test host name points to this computer (a line in /etc/hosts),
        and nothing listens there. 4 failures are real and are in the checkout form.»
```

## 4. A signal is not the fault

A red mark, an alert or a record says that something looked wrong to a script. Check what the script looked at.

```
- «check failed on main» every day      → the check needs a pull request and runs on a push too: it can only fail there
- «a run is in progress» for five weeks → a stuck record of an old run, not live work
- «version 1.9 failed» on the board     → the version runs and answers; the step that records the result looked too early
- many red runs at the same minute      → may be the forge itself: read its status page before you read the code
```

For each signal say one of: the fault is real · the signal is wrong (and why) · not known yet.
A wrong signal is a finding of its own: name it, so the owner stops seeing it.

## 5. The stand is not production

A local stack, a preview and a test run differ from production in configuration, data and integrations.
Something that fails only on the stand may be the stand. Something that passes only on the stand proves little.

```
Bad:   «Checkout is broken: it says orders are not accepted yet.»
Good:  «On the local stack checkout says orders are not accepted: the flag that opens it is not set there.
        Production has the flag. This is the stand, not a bug.»

Bad:   «Tested on a real database, 25 of 25 green.»
Good:  «25 of 25 green on a temporary local database with the carrier stubbed.
        Not proven: a real install and a real purchase on the test account.»
```

Say exactly what ran and where. «Live» means the real system with real integrations, nothing else.

## 6. Find a path that works, and the history

Take a case where the same thing works and compare it with the failing one: inputs, settings, version, order
of steps. The earliest difference is your lead. Then read the history: when did it last work, what changed
since. The newest nearby change is a suspect, not a culprit.

«It worked before» is strong evidence. It means the feature is right and something changed. Find the change.
Never propose to remove a feature because it fails now.

```
Owner: documents of this type worked before!
Bad:   Then we drop this type until we have live data.
Good:  It worked in 2.7.1 and fails in 2.8.0. Between them the status table changed: code 11 was added and
       the «document» branch was moved under it. With code 11 mapped as before, the document type works again.
```

## 7. Change one thing

Name the smallest change that must flip the result if your cause is true. Make only that change and look.
Also name what would prove you wrong, and check it. Keep a result that contradicts you; do not explain it away.

```
Cause I believe: the cart is lost because the login makes a new session id.
If true:         keeping the old session id on login keeps the cart.            → tried: the cart stays ✅
Would disprove:  the cart is also lost without a login, after a page reload.    → tried: it stays ✅
```

## 8. Check your own hands first

When something that worked stops working during your session, look first at what you and your workers
changed, started or stopped. Blame somebody else only with evidence.

```
Bad:   «The other team's service is down, nothing we did.»
Good:  «It fell at 18:02. At 18:01 my worker restarted the stack with a new env file. I check that first.»
```

## 9. A report is evidence, not a fact

A worker's report, a review finding and a model's explanation are claims. Before a ticket is filed or a fix is
started, check the load-bearing claim yourself: open the file, run the command, look at the page.

```
Worker: «The webhook has no authentication, anyone can call it.»
Bad:    (files a security ticket)
Good:   (reads the route: it is behind the guard chain, the worker read a test fixture)
        «Not confirmed: the route has the guard. The worker read the fixture file. No ticket.»
```

The same holds for a blocker. Before you say «this cannot be done» or «somebody else must grant access», look
how the owner did the same thing before.

## 10. «Fixed» means the person's path works

Not «the code changed», not «the test passes». Repeat step 2 after the fix, on the same path, and say what you saw.

```
Bad:   «Fixed, the header is sticky now.»              ← the next day the owner still sees content above the header
Good:  «Fixed and checked on a 390 px screen: I scrolled to the bottom and back, the header stays on top,
        nothing shows above it. Desktop: the same.»
```

## What a diagnosis says

Give it in this shape. A part you do not have stays, with «not known».

```
Seen:        what the person sees, where, how often — and that you reproduced it (or why not)
Cause:       trigger · mask · symptom
Proven by:   the one change that flipped it; the working case it was compared with
Not proven:  what you assumed and did not check
Signals:     which red marks are real, which are wrong
Next:        the fix you propose — it waits for the owner's word
```

## When somebody else investigates

You brief a worker to find a cause, and you judge what it brings back. You do not take over its investigation.

- The brief asks for exactly the parts of «What a diagnosis says»: seen, cause (trigger, mask, symptom), proven by,
  not proven, signals.
- A report without «proven by» is a guess, however sure it sounds. Send one focused follow-up for the missing part.
- When a fix is authorised, the reproduction becomes the regression test.
