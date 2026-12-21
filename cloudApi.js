// Free Cloud Engine connector: triggers GitHub Actions directly from your phone browser
// and loads live US trends without needing a paid backend server.

const STORAGE_KEY = 'aether_cloud_cfg_v2';

export function getCloudConfig() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
  } catch {
    return {};
  }
}

export function saveCloudConfig(cfg) {
  const merged = { ...getCloudConfig(), ...cfg };
  localStorage.setItem(STORAGE_KEY, JSON.stringify(merged));
  return merged;
}

export async function triggerCloudRender({ topic, channel, format, voice = 'andrew', upload = false, privacy = 'private' }) {
  const { ghOwner, ghRepo, ghToken } = getCloudConfig();
  if (!ghOwner || !ghRepo || !ghToken) {
    throw new Error('Connect your free GitHub repo & token in Settings first.');
  }
  const url = `https://api.github.com/repos/${ghOwner.trim()}/${ghRepo.trim()}/actions/workflows/generate-video.yml/dispatches`;
  const resp = await fetch(url, {
    method: 'POST',
    headers: {
      Accept: 'application/vnd.github+json',
      Authorization: `Bearer ${ghToken.trim()}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      ref: 'main',
      inputs: {
        topic: topic || '',
        channel: channel || 'Tech Briefing',
        format: format === 'Long-Form' || String(format).includes('16:9') ? 'longform_16_9' : 'shorts_9_16',
        voice,
        upload: upload ? 'true' : 'false',
        privacy,
      },
    }),
  });
  if (!resp.ok) {
    const errText = await resp.text();
    throw new Error(`GitHub Actions error (${resp.status}): ${errText.slice(0, 140)}`);
  }
  return { ok: true, actionsUrl: `https://github.com/${ghOwner.trim()}/${ghRepo.trim()}/actions` };
}

export async function fetchCloudRuns() {
  const { ghOwner, ghRepo, ghToken } = getCloudConfig();
  if (!ghOwner || !ghRepo) return [];
  const headers = { Accept: 'application/vnd.github+json' };
  if (ghToken) headers.Authorization = `Bearer ${ghToken.trim()}`;
  const resp = await fetch(
    `https://api.github.com/repos/${ghOwner.trim()}/${ghRepo.trim()}/actions/workflows/generate-video.yml/runs?per_page=8`,
    { headers }
  );
  if (!resp.ok) return [];
  const data = await resp.json();
  return (data.workflow_runs || []).map((r) => ({
    id: r.id,
    runNumber: r.run_number,
    status: r.status,
    conclusion: r.conclusion,
    createdAt: r.created_at,
    url: r.html_url,
  }));
}

export async function loadLiveUsTrends() {
  // 1. Try local Vite dev middleware (/api/trends)
  try {
    const r = await fetch('/api/trends');
    if (r.ok) {
      const d = await r.json();
      if (d.items && d.items.length) return d.items;
    }
  } catch {
    // static GitHub Pages mode
  }
  // 2. Try GitHub Actions synced US trends JSON (./data/trends.json)
  try {
    const r = await fetch('./data/trends.json', { cache: 'no-store' });
    if (r.ok) {
      const d = await r.json();
      if (d.items && d.items.length) return d.items;
    }
  } catch {
    // fallback below
  }
  // 3. Direct browser-side US Reddit rising fallback (works 100% free on GitHub Pages)
  const subs = [
    ['technology', 'Tech Briefing'],
    ['todayilearned', 'History, Unpacked'],
    ['personalfinance', 'Money, Decoded'],
    ['gaming', 'Pixel Lore'],
  ];
  const results = [];
  for (const [sub, channel] of subs) {
    try {
      const r = await fetch(`https://www.reddit.com/r/${sub}/hot.json?limit=5`);
      if (!r.ok) continue;
      const j = await r.json();
      for (const c of j?.data?.children || []) {
        const d = c.data;
        if (!d || d.stickied || d.over_18) continue;
        results.push({
          title: d.title,
          virality_score: Math.min(98, 74 + Math.min(24, Math.floor((d.ups || 0) / 400))),
          format: d.title.length < 95 ? 'Short 9:16' : 'Long-Form 16:9',
          channel,
          source: `Reddit US · r/${sub}`,
          url: `https://reddit.com${d.permalink}`,
        });
      }
    } catch {
      // ignore blocked sub
    }
  }
  return results;
}

export async function draftScenesWithGemini(topic, isShort) {
  const { geminiKey } = getCloudConfig();
  if (!geminiKey) return null;
  const prompt = `Write a high-retention US YouTube ${isShort ? 'Short (9:16, 4-5 punchy scenes, 3-5 sec each, looping ending)' : 'Long-Form intro (16:9, 5-6 scenes, 5-7 sec each)'} about: "${topic}".
Return ONLY a JSON array of objects: [{"text": "short punchy caption line", "duration": 4, "visual": "Aurora|Orbit|Signal grid|Neon waves"}]. No markdown.`;
  const resp = await fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${encodeURIComponent(geminiKey.trim())}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }] }),
    }
  );
  if (!resp.ok) return null;
  const data = await resp.json();
  const raw = (data?.candidates?.[0]?.content?.parts?.[0]?.text || '').replace(/```json|```/g, '').trim();
  const parsed = JSON.parse(raw);
  return Array.isArray(parsed) && parsed.length ? parsed : null;
}
