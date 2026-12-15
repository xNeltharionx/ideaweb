# Idea Web

A personal idea library you can install on your phone and computer. Save notes, links, images and videos, tag them with categories, connect them, and browse them as a grid, a freeform board, or a web graph.

- **Share from any app** (TikTok, YouTube, Instagram, your gallery): once installed on Android, Idea Web shows up in the Share menu and every share becomes an idea in your Inbox.
- **Syncs** between devices through your own free Supabase project. Your ideas are private to your login.
- **Works offline.** Changes wait on the device and upload when you're back online.

## Set up (one time)

1. **Supabase**: create a free project at supabase.com.
   - SQL Editor → New query → paste all of `setup.sql` → Run.
   - Authentication → Sign In / Providers → Email: optionally turn off **Confirm email** so new accounts work right away.
   - Project Settings → API: copy the **Project URL** and the **anon / publishable key** into `config.js`.
2. **Hosting**: push this folder to a GitHub repository and turn on GitHub Pages (Settings → Pages → Deploy from branch → `main` / root).
3. **Install**
   - Android: open the site in Chrome → ⋮ → **Install app** (or Add to Home screen → Install).
   - Computer: open the site in Chrome or Edge → the install icon in the address bar.
4. Open the app, tap **Sign in to sync**, create your account, and sign in with the same account on every device.

## Files

- `index.html`: the whole app
- `sw.js`: offline cache and the share receiver
- `manifest.webmanifest`: app name, icons and the share target
- `config.js`: your Supabase URL and public key
- `setup.sql`: database tables, privacy rules and file storage
- `vendor/`: supabase-js 2.120.1 and d3 7.9.0

When you change the app, bump `VERSION` in `sw.js` so installed copies pick up the new files.
