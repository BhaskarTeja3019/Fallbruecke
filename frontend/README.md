# frontend/

What people see. No app code.

- `templates/` HTML pages (Django templates + HTMX), one folder per area: `cases/`, `lawyers/`, `console/`, `billing/`, `accounts/`, `core/`.
  `layouts/app.html` (signed in) and `layouts/plain.html` wrap every page; `partials/` holds shared pieces.
- `static/` files sent to the browser as they are: `css/app.css` (compiled, do not edit), `js/app.js`, `fonts/`, `icons/` (lucide), `brand/` (logo).
- `assets/tailwind.css` the design source: colours, fonts, buttons, cards, animations. After editing it, rebuild:
  `npx @tailwindcss/cli@4.1.18 -i frontend/assets/tailwind.css -o frontend/static/css/app.css --minify`
- `brand/` logo design files and the scripts that drew them.
