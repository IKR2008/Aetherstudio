# AetherStudio US Autopilot — 100% Free Phone Setup Guide (₹0)

Run your entire US-targeted YouTube Shorts (9:16) & Long-Form (16:9) video automation studio right from your **Android phone** for **₹0**.

- **Phone App (GitHub Pages):** Control dashboard you can install on your Android home screen.
- **Free Cloud Renderer (GitHub Actions):** Automatically researches live US trends, writes original scripts with Gemini Free Tier, generates free American neural voiceovers (`edge-tts`), downloads copyright-free 1080p Pexels/Pixabay footage, burns in viral word-by-word captions, runs the 5-point Copyright Controller, and uploads to YouTube on US peak schedules (**12:00 PM & 6:00 PM EST**).

---

## Step 1: Get Your 2 Free API Keys (Takes 2 Minutes on Phone)

1. **Free Gemini API Key (AI Scriptwriter):**
   - Open [Google AI Studio](https://aistudio.google.com/apikey) on Chrome.
   - Tap **Create API Key** and copy it (`GEMINI_API_KEY`).
2. **Free Pexels API Key (Copyright-Free HD 9:16 & 16:9 Stock Videos):**
   - Open [Pexels API](https://www.pexels.com/api/) → Sign up free → Copy your key (`PEXELS_API_KEY`).
   - *(Optional backup)* You can also grab a free key at [Pixabay API](https://pixabay.com/api/docs/) (`PIXABAY_API_KEY`).

*(Voiceovers use **Edge-TTS** and trend crawling uses **Google Trends US + Google News US + Reddit US**—zero API keys needed!)*

---

## Step 2: Upload This Project to a Free GitHub Repo (From Your Phone)

1. Create a free account at [github.com](https://github.com) and create a new repository named `aetherstudio-us` (Public or Private).
2. Unzip `AetherStudio-US-Autopilot.zip` and upload all files & folders (including `.github/workflows/`, `engine/`, `public/`, `src.jsx`, `Studio.jsx`, `style.css`, `package.json`, `vite.config.mjs`, `index.html`) to the `main` branch.
3. Go to **Repo Settings → Secrets and variables → Actions → New repository secret**, and add:
   - `GEMINI_API_KEY` = your Gemini key
   - `PEXELS_API_KEY` = your Pexels key
   - *(Optional)* `PIXABAY_API_KEY` = your Pixabay key

---

## Step 3: Turn On Your Free Phone Website (GitHub Pages)

1. In your GitHub repo, go to **Settings → Pages**.
2. Under **Build and deployment → Source**, choose **GitHub Actions**.
3. Go to the **Actions** tab → open **Deploy Phone Dashboard (GitHub Pages)** → tap **Run workflow**.
4. In ~1 minute, your live website URL (`https://<your-username>.github.io/aetherstudio-us/`) is live!
5. Open that URL in Chrome on your Android phone → tap the **3 dots (⋮) → Add to Home screen**. It now works like a native dark-mode app.

---

## Step 4: Connect Your Phone App to the Cloud Video Engine

1. On GitHub, go to **Settings (profile) → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
   - Select your `aetherstudio-us` repo.
   - Under **Repository permissions**, set **Actions: Read and write**.
   - Generate and copy the token.
2. Open your **AetherStudio** app on your phone → tap **Settings & API Hub** → enter your **GitHub Username**, **Repo Name** (`aetherstudio-us`), and **Token** → tap **Save Cloud Connection**.
3. Now go to **Video Studio** (or **US Trend Crawler**), pick any US topic, choose **Shorts · 9:16** or **YouTube · 16:9**, choose an American voice (`Andrew`, `Ava`, `Christopher`), and tap **Generate Real 1080p US Video in Cloud (Free)**.
4. Wait ~2 minutes, then tap **Open Cloud Progress** → scroll down to **Artifacts** to download your finished 1080p `.mp4` right to your phone!

---

## Step 5 (Optional): Enable 100% Automatic YouTube Uploads

When you're ready for the cloud engine to upload directly to your YouTube channel (as Private drafts or Public at US peak times):

1. Open [Google Cloud Console](https://console.cloud.google.com/) → Create a free project → Enable **YouTube Data API v3**.
2. Create an **OAuth 2.0 Client ID** (Web application, redirect URI `https://developers.google.com/oauthplayground`).
3. Visit [OAuth 2.0 Playground](https://developers.google.com/oauthplayground) → gear icon → check *Use your own OAuth credentials* → paste your Client ID & Secret → authorize scope `https://www.googleapis.com/auth/youtube.upload` → exchange for a **Refresh Token**.
4. Add 3 more GitHub Repository Secrets:
   - `YT_CLIENT_ID`
   - `YT_CLIENT_SECRET`
   - `YT_REFRESH_TOKEN`
5. In AetherStudio's Video Studio, switch **YouTube Upload Mode** to **Private Draft** (safest for review) or **Public Live**.
