# Room for a sofa

Find a blue sofa or loveseat up to 60 inches wide. Each participant tries a photo grid and a comparison list drawn from the same six real product listings. The app assigns the layouts to A and B for the session. Saving a qualifying item in each layout unlocks a preference ballot. The result reveals the assignment after the vote.

## Run the preview

From this directory, use Node.js 24 and npm.

```sh
npm ci
npm run build
npm start
```

Open the [local preview](http://127.0.0.1:3000). The URL records the experiment, layout and selected product. The browser's anonymous session cookie and the SQLite database in `.study/` reconnect a returning participant with their completed tasks and ballot. A different browser profile starts a new session.

## Test the study

After building, run the browser tests against local servers. If Google Chrome is installed, use `UI_BROWSER_CHANNEL=chrome npm test`. For Playwright Chromium, install it once with `npx playwright install chromium`, then run `npm test`. The tests use temporary databases and label their ballots as automated. An automated ballot verifies persistence. Measuring human preference requires participants.

The suite covers navigation and image digests on desktop and mobile widths, invalid choices, conflicting votes, simultaneous tabs, and an exact product link reopened after a server restart. [Browser tests](tests/study.spec.js)

## Optional Archil replay

This opt-in check uses a metered sandbox and an existing disk. From this directory, install the SDK into the isolated tools directory and set `ARCHIL_API_KEY`, `ARCHIL_REGION` and `ARCHIL_DISK_ID` for your account. The browser setup above also applies here.

```sh
npm install --prefix .archil-sdk --no-audit --no-fund disk@1.19.1
UI_BROWSER_CHANNEL=chrome node tests/archil-preview.mjs --live
```

The runner starts a sandbox, builds the same app, and reaches its private port through a loopback tunnel. It saves a test ballot, stops and restarts the sandbox, then reopens the exact product and checks the ballot. The sandbox writes a small receipt to the mounted disk. A fresh read-only worker verifies its digest. The runner stops the sandbox and leaves its root disk and the receipt available for inspection. The assertions exercise a local browser using the tunnel. Physical phone access is a separate check. [Replay code](tests/archil-preview.mjs) · [Archil SSH and port forwarding](https://docs.archil.com/compute/sandboxes/ssh-and-ports)

## Catalog and image credits

Images and listings © Amazon.com, distributed with Amazon Berkeley Objects under CC BY 4.0. The catalog shortens titles for display and records the source URL and SHA-256 digest for each unchanged publisher thumbnail. The dataset builders include Matthieu Guillaumin, Thomas Dideriksen, Kenan Deng, Himanshu Arora, Arnab Dhua, Xi (Brian) Zhang, Tomas Yago-Vicente, Jasmine Collins, Shubham Goel and Jitendra Malik. [Publisher attribution](https://amazon-berkeley-objects.s3.amazonaws.com/index.html#attribution) · [License](https://creativecommons.org/licenses/by/4.0/) · [Catalog](catalog.json) · [Source listings](evidence/abo-listings.jsonl)
