# batuhanyigitt.github.io

Portfolio of Batuhan Yiğit, applied AI engineer in Poznań. The website and the code behind it live in this one
repository. Site: https://batuhanyigitt.github.io

| Folder or file | What it is | Try it |
| --- | --- | --- |
| [index.html](index.html) | The portfolio: one product, the projects inside it, and how each was measured | [Site](https://batuhanyigitt.github.io) |
| [demo.html](demo.html) | A click-through copy of the platform's console with an invented shop. Runs in the browser; nothing is sent anywhere | [Demo](https://batuhanyigitt.github.io/demo.html) |
| [shop/](shop) | Oakline Home, the invented shop the console is connected to: storefront, checkout with a demo payment, product pages with schema.org data | [Shop](https://batuhanyigitt.github.io/shop/) |
| [shop/admin/](shop/admin) | A demo copy of the shop owner's admin screens: orders, statuses, AgentReady's notes, products, the plugin page. Not WordPress | [Admin](https://batuhanyigitt.github.io/shop/admin/) |
| [shared/](shared) | The shop's orders, kept in the browser and shared by the shop, its admin and the console; the order rules | |
| [agentready-platform/](agentready-platform) | AgentReady Platform: console, gateway, CommerceFlow (orders), KnowledgeCore (shop rules), AgentReady (storefront and agent tests) | `make demo` |
| [voice/](voice) | Ari, the shop owner's voice assistant: an ElevenLabs agent with twelve tools that run in the browser on the demo shop's data, and a free scripted sample | [Ari](https://batuhanyigitt.github.io/voice/) |

## How the parts connect

- The console in `demo.html` follows `agentready-platform/console`: the same areas, colours and pages, with invented data.
- An order placed in `shop/` is checked by the rules in `shared/oakline.js` (a small copy of CommerceFlow's), appears in
  `demo.html` and `shop/admin/`, and a decision in the console comes back to the admin as a status and a private note. The
  data stays in the browser's localStorage; "Reset demo data" in the admin starts over.
- The console's storefront page reads `shop/api/products.json` and every product page, as AgentReady does, and sends a
  scripted test agent to buy. The verdict is read from the shop's orders. `python3 shop/build.py` rebuilds these files.
- Ari's tools (`voice/tools.js`) read and change the same shop data, so a decision made by voice shows up in the admin
  and the console. Tool answers carry no customer names or streets, and a decision, a status change or an answer is
  refused unless the call says the owner confirmed it. The agent's prompt and settings are in `voice/agent/`.
- ElevenLabs accepts conversations for Ari only from this site and from localhost, at most 2 at a time and 40 a day.

## Checks

```sh
node --test voice/tools.test.mjs                       # Ari's tools: facts, privacy, confirmations
cd agentready-platform && make setup && make test      # platform, offline suites
```

## Licences

- `agentready-platform/` is a snapshot of a private development repository at commit `f281ba0` (26 December 2026),
  without its history and without internal sales and contract notes. It is public to be read, not reused: see
  [its LICENSE](agentready-platform/LICENSE). Its WordPress plugin is GPL-2.0-or-later.
- `voice/vendor/` holds the ElevenLabs browser client 1.45.0 (MIT, licence file beside it).
- An earlier Turkish booking assistant is kept on the `voice-booking-agent` branch.
- The fonts Figtree and Bricolage Grotesque (SIL Open Font License) load from jsDelivr; without them the pages fall back to
  system fonts.

All shops, people, orders and appointments in this repository are invented.

## Preview on your computer

```sh
python3 -m http.server 8000
```

Then open http://localhost:8000. To show the LinkedIn button, put your profile address in `const LINKEDIN = ""` near the
end of `index.html`.
