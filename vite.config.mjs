import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const decode = (s) =>
  s
    .replace(/<!\[CDATA\[|\]\]>/g, '')
    .replace(/&amp;/g, '&')
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&apos;/g, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .trim();

function liveUsTrends() {
  return {
    name: 'aether-live-us-trend-feed',
    configureServer(server) {
      server.middlewares.use('/api/trends', async (_req, res) => {
        try {
          const urls = [
            ['Google Trends US', 'https://trends.google.com/trending/rss?geo=US'],
            ['Google News US · Tech', 'https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en'],
            ['Google News US · Business', 'https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-US&gl=US&ceid=US:en'],
            ['Google News US · Science', 'https://news.google.com/rss/headlines/section/topic/SCIENCE?hl=en-US&gl=US&ceid=US:en'],
          ];
          const lists = await Promise.all(
            urls.map(async ([source, url]) => {
              const r = await fetch(url, { headers: { 'User-Agent': 'AetherStudio-US/2.0 RSS' } });
              if (!r.ok) return [];
              const xml = await r.text();
              return [...xml.matchAll(/<item>([\s\S]*?)<\/item>/g)].slice(0, 8).map((m, idx) => {
                const get = (k) => decode((m[1].match(new RegExp(`<${k}[^>]*>([\\s\\S]*?)<\\/${k}>`)) || [])[1] || '');
                return {
                  title: get('title').replace(/\s-\s[^-]+$/, ''),
                  url: get('link'),
                  source,
                  virality_score: source.includes('Trends') ? 96 - idx * 2 : 88 - idx * 2,
                  format: idx % 3 === 0 ? 'Long-Form 16:9' : 'Short 9:16',
                  channel: source.includes('Business') ? 'Money, Decoded' : source.includes('Science') ? 'History, Unpacked' : 'Tech Briefing',
                };
              });
            })
          );
          const seen = new Set();
          const items = lists
            .flat()
            .filter((x) => x.title && !seen.has(x.title) && (seen.add(x.title), true))
            .slice(0, 24);
          res.setHeader('Content-Type', 'application/json');
          res.setHeader('Cache-Control', 'no-store');
          res.end(JSON.stringify({ region: 'US', items, updatedAt: new Date().toISOString() }));
        } catch (e) {
          res.statusCode = 502;
          res.setHeader('Content-Type', 'application/json');
          res.end(JSON.stringify({ error: 'Live US trend feed could not be reached', detail: String(e.message) }));
        }
      });
    },
  };
}

export default defineConfig({
  base: './',
  plugins: [react(), liveUsTrends()],
  server: { host: '0.0.0.0', allowedHosts: true },
});
