# Voice booking agent

A caller talks to an AI assistant in Turkish and books, finds or cancels a hairdresser appointment.
The salon is fictional. The appointment appears in the calendar next to the conversation.

## How it works

```
caller's voice -> ElevenLabs agent (speech, language model) -> tool call
                                                                 |
page in the browser  <-  result  <-  local server (FastAPI)  <---+
                                        |
                                     SQLite calendar
```

The language model leads the conversation, but it cannot write to the calendar. It can only ask, and
`engine.py` decides:

- Two appointments for one person never overlap. The check and the save are one database transaction.
- The same request sent twice gives one appointment.
- Closed days, past times and times that are not on offer are refused, with a sentence the agent can say.
- An appointment can only be found or cancelled with the phone number it was booked with.
- Times are stored in UTC and shown in Warsaw time, so clock changes do not move them.

The tools run in the browser page ("client tools"), so nothing on this computer is open to the internet.

## Run it

You need Python 3.12 and an ElevenLabs agent set up from the files in `agent/`.

```
cp .env.example .env
```

Write the agent ID into `.env`, then double-click `start.command`. The page opens at
http://localhost:8765. "Konuşmaya başla" is a voice call; "Yazarak dene" is the same agent in text.

## Tests

`pytest` checks the booking rules, the server and that the agent's tools match the code. No network needed.

The agent itself has four tests on ElevenLabs, run on 29 December 2026 with `gpt-6-luna`, once each,
with made-up tool answers: 4 of 4 passed. They cover looking in the calendar before offering a time, not
claiming a refused booking, not revealing other customers, and one full booking. One run each is a first
check, not a measurement.

## Limits

- Anyone who knows a phone number can look up and cancel its appointments. A real salon needs a code by SMS.
- The page and the calendar have no login, so the server listens on this computer only.
- Voice, transcripts and the phone number said in the call go to ElevenLabs. Audio is not kept there;
  transcripts are kept for 30 days. Use made-up names and numbers.
- `agent/` is a copy of the agent's settings. Changing it does not change the agent.
