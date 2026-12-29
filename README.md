# batuhanyigitt.github.io

Portfolio of Batuhan Yiğit, applied AI engineer in Poznań. The website and the code behind it live in this one
repository. Site: https://batuhanyigitt.github.io

| Folder or file | What it is | Try it |
| --- | --- | --- |
| [index.html](index.html) | The portfolio: one product, the projects inside it, and how each was measured | [Site](https://batuhanyigitt.github.io) |
| [demo.html](demo.html) | A click-through copy of the platform's console with an invented shop. Runs in the browser; nothing is sent anywhere | [Demo](https://batuhanyigitt.github.io/demo.html) |
| [agentready-platform/](agentready-platform) | AgentReady Platform: console, gateway, CommerceFlow (orders), KnowledgeCore (shop rules), AgentReady (storefront and agent tests) | `make demo` |
| [voice-booking-agent/](voice-booking-agent) | A Turkish voice assistant that books hairdresser appointments: ElevenLabs agent, FastAPI, SQLite | `./start.command` |
| [voice/](voice) | The voice agent on this site: the same booking rules in JavaScript, a credit-free demo, and the live agent | [Voice agent](https://batuhanyigitt.github.io/voice/) |

## How the parts connect

- The console in `demo.html` follows `agentready-platform/console`: the same areas, colours and pages, with invented data.
- `voice/engine.js` is the browser copy of `voice-booking-agent/src/bookingagent/engine.py`. `voice/parity.test.mjs`
  sends 29 steps to both and checks that every answer is the same.
- On the site, the live voice agent calls its four tools in the browser instead of the FastAPI server. ElevenLabs
  accepts conversations for it only from this site and from localhost, at most 2 at a time and 40 a day.

## Checks

```sh
PYTHON=python3.12 node --test voice/parity.test.mjs          # browser rules = Python rules
cd voice-booking-agent && pip install -e '.[dev]' && pytest   # booking rules and API
cd agentready-platform && make setup && make test            # platform, offline suites
```

## Licences

- `agentready-platform/` is a snapshot of a private development repository at commit `f281ba0` (26 December 2026),
  without its history and without internal sales and contract notes. It is public to be read, not reused: see
  [its LICENSE](agentready-platform/LICENSE). Its WordPress plugin is GPL-2.0-or-later.
- `voice/vendor/` holds the ElevenLabs browser client 1.45.0 (MIT, licence file beside it).
- The fonts Figtree and Bricolage Grotesque (SIL Open Font License) load from jsDelivr; without them the pages fall back to
  system fonts.

All shops, people, orders and appointments in this repository are invented.

## Preview on your computer

```sh
python3 -m http.server 8000
```

Then open http://localhost:8000. To show the LinkedIn button, put your profile address in `const LINKEDIN = ""` near the
end of `index.html`.
