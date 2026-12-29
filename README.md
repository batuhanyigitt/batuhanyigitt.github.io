# batuhanyigitt.github.io

Portfolio of Batuhan Yiğit, applied AI engineer in Poznań.

- `index.html`: the portfolio. One product, AgentReady Platform, and the four projects inside it, with measured results.
- `demo.html`: an interactive demo of the platform's console with an invented shop. It runs in the browser; nothing is sent anywhere.

Static HTML, CSS and JavaScript, no build step and no tracking. The fonts Figtree and Bricolage Grotesque (SIL Open Font
License) load from jsDelivr; without them the pages fall back to system fonts.

Preview on your computer:

```sh
python3 -m http.server 8000
```

Then open http://localhost:8000. To show the LinkedIn button, put your profile address in `const LINKEDIN = ""` near the
end of `index.html`.
