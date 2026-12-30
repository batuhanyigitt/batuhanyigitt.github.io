# batuhanyigitt.github.io

Portfolio of Batuhan Yiğit, applied AI engineer in Poznań. **Live site: https://batuhanyigitt.github.io**

**Contact: abatuhanyigitt@gmail.com** · open to Applied AI Engineer and Forward Deployed Engineer roles, in Poland or remote.

This repository holds only the built website. The source code of the products is private; I walk through it in a call,
or give read access to the private repositories, on request.

## What you can try

| Page | What it shows |
| --- | --- |
| [Portfolio](https://batuhanyigitt.github.io) | One product built from four AI projects, where each uses a model, and what was measured |
| [AgentReady console](https://batuhanyigitt.github.io/demo.html) | The shop owner's panel: orders the rules held, cited answers to customers in three languages, profit, cash, taxes, an adviser that calculates before it explains |
| [Demo shop](https://batuhanyigitt.github.io/shop/) | Oakline Home, an invented WooCommerce-style shop. Orders placed here are checked and appear in the console |
| [Shop admin](https://batuhanyigitt.github.io/shop/admin/) | The owner's order screens: statuses, AgentReady's private notes, products, the plugin page |
| [Ari, the voice assistant](https://batuhanyigitt.github.io/voice/) | Talk to your shop: today's overview, held orders decided with your yes, customer answers, product texts and posts, storefront checks. A free sample runs without AI |

## Features

- **Order review with a human decision.** Deterministic rules check every order (postcodes, amounts, notes that try to
  instruct the reviewer). A model only suggests approve, ask or cancel for flagged orders, with evidence; the owner
  decides, and the decision goes back to WooCommerce as a status and a private note.
- **Answers that cite the shop's own rules.** Customer questions in Polish, German and Turkish are answered from the
  shop's documents, quoting the sentence and its source, or saying that the rules do not answer.
- **Storefront readiness for AI shopping agents.** Reads the product API and every product page, compares prices and
  stock, checks schema.org data, and finds text that buyers cannot see. Test agents buy within a budget, and the
  verdict comes from the shop's orders, not from the agent.
- **A voice assistant with fixed limits.** Twelve tools, no customer names or streets sent to the model, and every
  change refused in code without the owner's confirmation.
- **Privacy and safety.** The shop plugin never sends customer data; names and addresses are masked before any model
  call; live AI use is capped per day.

## Measured

| | |
| --- | --- |
| Suggested action matches the label, live model, 40 orders | 100% |
| Notes that try to talk the reviewer into an approval | 72 / 72 refused |
| Latency p50 / p95, live | 2.4 s / 3.2 s |
| Cost per 1,000 order reviews, live | ≈ $0.20 |
| Answerable questions with the key fact quoted / unanswerable ones abstained | 19 / 24 · 14 / 16 |
| Python test functions across the platform | 799 |

All shops, people, orders and messages on the site are invented. See [LICENSE](LICENSE): all rights reserved.
