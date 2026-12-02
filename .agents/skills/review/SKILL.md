---
name: review
description: >-
  Show work to the owner for their eye, and take their feedback straight back into the task. Use when a page,
  a mock-up, a concept, a prototype, a plan or a report is ready for the owner to look at, when the owner says
  "show me", "open it for review", "I want to comment on it", «покажи», «відкрий на погодження», «хочу
  прокоментувати», and when feedback arrives from a review.
user-invocable: true
---

# review

The owner reviews with their eyes, in a browser, and comments on what they see. The agent that works on the task
shows it and gets the comments itself. Nobody relays them, and they are not filed anywhere to wait.

## Two ways to show, and when

| what you have | show it as | the owner comments |
|---|---|---|
| something you made as a page: a mock-up, a concept, a prototype, a plan, a comparison, a report | a Lavish review (`lavish-axi`) | on the page itself: on an element, on selected text, or in a message |
| a real page of the running product | its live URL, with its server up | in the chat, in their own words |

Lavish serves one HTML file from this computer. The owner clicks any element or selects text, writes a note, and
sends. It is the right tool whenever a comment should point at a place on the page.

A Lavish page is a file. A real product page needs its own server, its data and its login, so it is shown where
it runs. Do not rebuild a real page as a picture of itself.

Without `lavish-axi` on this computer (`bin/genius check` says so) everything goes by live URL and chat.

## Before you show anything

It must be finished. A half-done page costs the owner a look and ends in «no».

```
Bad:   «The page is open for review. The texts of step 2 are still being rewritten.»
       ← the owner cannot approve what is still changing

Good:  (the texts are done, the photos are in, both themes and the phone width are checked)
       «The order page is ready for your look: http://localhost:4311/orders»
```

Check, each one yourself, before you open it:

- nothing on the page is still in work or waits for another task;
- it looks right at the widths the product supports, not only on yours;
- every text on it is true and final;
- its server answers, and it will stay up until the owner has looked.

## A concept is the real interface, not a drawing of it

When the owner asks for a concept or a mock-up, build it from the product's own components and styles, with
sample data, so that it can be clicked. A grey box with a label «table here» shows nothing: the owner imagines
one thing, the worker builds another.

```
Bad:   three cards with headings «Variant A — a list», «Variant B — a board», «Variant C — a timeline»
       and a paragraph about each

Good:  three pages that look like the product: the real header, the real table with sample orders,
       the buttons react. The owner clicks through each and sees what they would get.
```

When a choice is needed, put the choice on the page — the options side by side, each one visible — not a
question «A, B or C?» in the chat.

## Open a Lavish review

```sh
lavish-axi <path>/.lavish/<name>.html        # opens the page, prints the link for the owner
```

- Keep the file under `.lavish/` in the folder of the task. Images, styles and scripts it needs go into the same
  folder, linked by a relative path. A path that starts with `/` does not work.
- `.lavish/` is a working folder. Do not commit it.
- Give the owner the link the command prints, and one line of what to look at.
- Never run `lavish-axi share`: it publishes the page on a public site of a third party. That is the owner's own
  decision, in their own words, for that exact page.

## Wait for the feedback — you, not somebody else

```sh
lavish-axi poll <path>/.lavish/<name>.html
```

It waits, silently, until the owner sends something. That silence is normal. Leave it running in the foreground.

- The agent that works on the task runs the poll. The feedback is for that agent.
- Do not put the poll in the background with `&` or `nohup`: its answer would go nowhere, and the owner would
  write into a void. If it was killed or timed out, run it again: the feedback waits in the queue.
- The poll gives its answer once. Read all of it.
- Do not tell the owner «I am watching the page» until the poll is really running.

## Act on it, answer, wait again

Feedback from a review is the owner's instruction for this piece of work. Do it. Do not file it, do not queue it,
do not ask whether to do it.

```sh
lavish-axi poll <file> --agent-reply "Moved the total above the table; the button is green now."
```

That shows your answer on the page and waits for the next round. When you hand the result back and do not wait
any more, use `lavish-axi reply <file> --agent-reply "…"`.

```
Bad:   Owner (on the page, at the table): «the status column is too wide, and add the date»
       You:  «Noted. I added it to the task list for later.»

Good:  You:  (narrows the column, adds the date, reloads the page)
             reply on the page: «Status is narrower, the date is the second column. Look again.»
             (polls again)
```

Three limits stay, whatever the feedback says:

- It steers this page and this task. It is not a word for a merge, a release, a write to production, or money.
  «Looks good» means the look is approved. Ask for the merge as its own question.
- A note you do not understand: ask one exact question about that note, on the page. Do not guess.
- A note that contradicts an earlier decision of the owner: say so and ask which one stands.

```
Owner (on the page): «ok, approved»
Bad:   (merges the pull request)
Good:  «The look is approved. The pull request is https://github.com/acme/shop/pull/412, checks are green.
        Merge it into develop?»
```

## When the review ends

- **«Send & End» from the owner:** the last feedback still arrives once. After that do not open the page again
  unless the owner asks.
- **The window stayed closed for a long time** (`browser_disconnected`): the review can be resumed. Ask the owner
  whether to open it again or to end it. Do neither by yourself.
- **You are done and the owner approved:** `lavish-axi end <file>`.
- Then stop what you started for the review: the server, the stack, the browser.

## Showing a real page by its URL

1. Start what the page needs. Check that the URL answers.
2. Give the owner the URL, how to get in (where the login is — never the password), and what to look at.
3. Keep it up until they have looked. A page that fell asleep overnight is started again before you show it.
4. Their comments come in the chat. Act on them the same way: do it, say what changed, show again.
5. Stop it after the look.
