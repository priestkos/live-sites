# Live sites

Open `index.html` to browse Priestkos’s sites and Grok apps. There is no build step. Without JavaScript, all links remain available, filters stay hidden and sites say **Not checked**.

## Reading a site entry

The browser checks each site when the page opens and when you return to the tab if the last check started at least five minutes ago. It does not poll. **Checked** shows the local time the request finished.

- **Live** means the browser read a successful HTTP response. The number is the request time in milliseconds.
- **HTTP 404**, **HTTP 500** or another error code means the browser could read that response.
- **Status unknown** means the browser could not read a response. Cross-origin restrictions, network errors and the eight-second timeout can all cause this. It does not mean the site is down.

**GitHub** shows the last repository push as of the lookup, not a deployment. **Saved** marks the date stored in the page, used until GitHub returns a usable date. Reload for a new snapshot.

## Edit the listings

Edit `index.html` directly. For a site, copy a `project` article and update its unique ID, repository name (`data-k`), check address (`data-url`), ISO timestamp (`data-push`), saved date and links. Update the site totals and footer links too.

For an app, copy a row in `#applist`. Update the number, link, text and `data-kind` to match a filter. Update the filter counts, section total and footer count. Adjust the counts in `tests/ui.cjs` when the listings change.

## Test locally

Set `CHROME_PATH` to your Chromium executable. Without it, the Python suite looks for `chromium`, `chromium-browser` or `google-chrome` on PATH and skips browser checks if none is found. The UI test needs Node.js and `playwright-core` available to Node (use `NODE_PATH` for a shared modules directory).

```sh
python -B -X utf8 -m unittest discover -s tests -v
node tests/ui.cjs
```

The health tests use two local servers. The UI test opens the local file and intercepts external requests. Neither test needs the listed sites to be online.
