import React, { useEffect, useRef, useState } from 'react';
import {
  Upload,
  Film,
  Music2,
  Plus,
  Trash2,
  Play,
  LoaderCircle,
  CheckCircle2,
  Clapperboard,
  AlertCircle,
  Pause,
  Cloud,
  Sparkles,
  ExternalLink,
  Volume2,
} from 'lucide-react';
import { triggerCloudRender, draftScenesWithGemini, fetchCloudRuns, getCloudConfig } from './cloudApi.js';

const styles = ['Aurora', 'Orbit', 'Signal grid', 'Neon waves'];
const US_VOICES = [
  ['andrew', 'Michael (Kokoro-82M) · US Natural'],
  ['christopher', 'Onyx (Kokoro-82M) · US Deep'],
  ['ava', 'Heart (Kokoro-82M) · US Energetic'],
  ['brian', 'Adam (Kokoro-82M) · US Documentary'],
  ['jenny', 'Bella (Kokoro-82M) · US Conversational'],
];

const initial = [
  { text: '90% of Americans miss this one hidden tech shift.', asset: null, duration: 4, visual: 'Aurora' },
  { text: 'While everyone watches the headlines, something massive is changing behind the scenes.', asset: null, duration: 5, visual: 'Orbit' },
  { text: 'Here is how it impacts your wallet—and why it starts right now.', asset: null, duration: 5, visual: 'Neon waves' },
];

export default function Studio({ notify, openSettings }) {
  const [format, setFormat] = useState('Shorts · 9:16');
  const [channel, setChannel] = useState('Tech Briefing');
  const [voice, setVoice] = useState('andrew');
  const [autoUpload, setAutoUpload] = useState(false);
  const [privacy, setPrivacy] = useState('private');
  const [scenes, setScenes] = useState(initial);
  const [music, setMusic] = useState(null);
  const [scoreOn, setScoreOn] = useState(true);
  const [topic, setTopic] = useState('');
  const [busy, setBusy] = useState(false);
  const [cloudBusy, setCloudBusy] = useState(false);
  const [aiDrafting, setAiDrafting] = useState(false);
  const [pct, setPct] = useState(0);
  const [done, setDone] = useState('');
  const [cloudLink, setCloudLink] = useState('');
  const [runs, setRuns] = useState([]);
  const [playing, setPlaying] = useState(false);

  const canvas = useRef(null);
  const timer = useRef(null);
  const files = useRef([]);
  const vertical = format.includes('9:16');
  const W = vertical ? 720 : 1280;
  const H = vertical ? 1280 : 720;
  const seconds = scenes.reduce((a, s) => a + (Number(s.duration) || 4), 0);

  const imgLoad = (url) =>
    new Promise((resolve) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = () => resolve(null);
      i.src = url;
    });

  const draw = async (t = 0) => {
    const c = canvas.current;
    if (!c) return;
    const ctx = c.getContext('2d');
    let elapsed = t;
    let idx = 0;
    for (; idx < scenes.length - 1 && elapsed > Number(scenes[idx].duration || 4); idx++) {
      elapsed -= Number(scenes[idx].duration || 4);
    }
    const s = scenes[idx] || scenes[0];
    const bg = ['#171427', '#102128', '#241b16', '#171e2a'][idx % 4];
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    const asset = s.asset && files.current.find((f) => f.name === s.asset);
    if (asset && asset.type.startsWith('image/')) {
      const im = await imgLoad(URL.createObjectURL(asset));
      if (im) {
        const scale = Math.max(W / im.width, H / im.height) * (1 + Math.min(0.08, elapsed * 0.015));
        const iw = im.width * scale;
        const ih = im.height * scale;
        ctx.globalAlpha = 0.8;
        ctx.drawImage(im, (W - iw) / 2, (H - ih) / 2, iw, ih);
        ctx.globalAlpha = 1;
      }
    } else {
      const phase = t * 1.7;
      const colors = ['#9173ff', '#41d8cf', '#ed8dca', '#f4c35e'];
      const color = colors[idx % colors.length];
      const g = ctx.createRadialGradient(
        W * (0.45 + Math.sin(phase * 0.45) * 0.17),
        H * (0.38 + Math.cos(phase * 0.31) * 0.12),
        0,
        W * 0.5,
        H * 0.4,
        W * 0.74
      );
      g.addColorStop(0, color + '70');
      g.addColorStop(0.48, '#36265a66');
      g.addColorStop(1, '#08090d');
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, W, H);
      ctx.globalAlpha = 0.28;
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      for (let n = 0; n < 8; n++) {
        const r = (n * 57 + phase * 32) % (Math.min(W, H) * 0.46);
        ctx.beginPath();
        if ((s.visual || styles[idx % 4]) === 'Signal grid') {
          const step = 70;
          for (let x = 0; x < W; x += step) {
            ctx.moveTo(x, 0);
            ctx.lineTo(x, H);
          }
          for (let y = 0; y < H; y += step) {
            ctx.moveTo(0, y);
            ctx.lineTo(W, y);
          }
        } else {
          ctx.ellipse(W * 0.5, H * 0.38, r, r * 0.58, phase * 0.08, 0, Math.PI * 2);
        }
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      for (let n = 0; n < 34; n++) {
        const x = (n * 197 + Math.sin(phase + n) * 36) % W;
        const y = (n * 113 + Math.cos(phase * 0.8 + n) * 48) % (H * 0.72);
        const rad = 2 + (n % 4);
        ctx.globalAlpha = 0.25 + (Math.sin(phase + n) * 0.18 + 0.18);
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(x, y, rad, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    }

    const grad = ctx.createLinearGradient(0, H * 0.42, 0, H);
    grad.addColorStop(0, '#07070b00');
    grad.addColorStop(1, '#07070bf2');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);

    ctx.fillStyle = '#a78bfa';
    ctx.fillRect(W * 0.09, H * 0.68, Math.max(4, W * 0.012), H * 0.15);
    ctx.textAlign = 'left';
    ctx.textBaseline = 'top';
    ctx.font = `700 ${vertical ? 56 : 46}px Arial`;
    ctx.fillStyle = '#fff';

    const words = (s.text || '').split(' ');
    const lines = [];
    let line = '';
    for (const word of words) {
      const test = line ? line + ' ' + word : word;
      if (ctx.measureText(test).width > W * 0.77 && line) {
        lines.push(line);
        line = word;
      } else line = test;
    }
    if (line) lines.push(line);
    let y = H * 0.68;
    lines.slice(0, 4).forEach((l) => {
      ctx.fillText(l, W * 0.12, y);
      y += vertical ? 72 : 58;
    });

    ctx.font = `600 ${vertical ? 20 : 18}px Arial`;
    ctx.fillStyle = '#c9c4d3';
    ctx.fillText('AETHERSTUDIO US  ·  100% COPYRIGHT-FREE', W * 0.09, H * 0.93);
    ctx.fillStyle = '#ffffff44';
    ctx.fillRect(W * 0.09, H * 0.965, W * 0.82, 5);
    ctx.fillStyle = '#a78bfa';
    ctx.fillRect(W * 0.09, H * 0.965, W * 0.82 * Math.min(1, t / Math.max(1, seconds)), 5);
  };

  useEffect(() => {
    draw(0);
    return () => clearInterval(timer.current);
  }, [format, scenes]);

  useEffect(() => {
    const pending = localStorage.getItem('aether_topic');
    if (pending) {
      setTopic(pending);
      const ch = localStorage.getItem('aether_channel');
      if (ch) setChannel(ch);
      const f = localStorage.getItem('aether_format');
      if (f) setFormat(f.startsWith('Long') ? 'YouTube · 16:9' : 'Shorts · 9:16');
      setScenes([
        { text: `Stop scrolling: ${pending} is bigger than you think.`, asset: null, duration: 4, visual: 'Aurora' },
        { text: `Here is the real US impact behind ${pending}—in 30 seconds.`, asset: null, duration: 5, visual: 'Orbit' },
        { text: `Watch closely what happens next—and subscribe for daily US breakdowns.`, asset: null, duration: 4, visual: 'Neon waves' },
      ]);
      localStorage.removeItem('aether_topic');
    }
    fetchCloudRuns().then(setRuns).catch(() => {});
  }, []);

  const addScene = () =>
    setScenes([...scenes, { text: 'Add your next scene…', asset: null, duration: 4, visual: styles[scenes.length % styles.length] }]);

  const makeScript = async () => {
    const subject = topic.trim() || 'US AI breakthrough';
    setAiDrafting(true);
    try {
      const aiScenes = await draftScenesWithGemini(subject, vertical);
      if (aiScenes) {
        setScenes(aiScenes.map((x, i) => ({ text: x.text, asset: null, duration: Number(x.duration) || 4, visual: x.visual || styles[i % 4] })));
        notify('Gemini AI drafted high-retention US scenes!');
        return;
      }
    } catch {
      // fall through to local viral template
    } finally {
      setAiDrafting(false);
    }
    setScenes([
      { text: `Nobody in America is talking about ${subject}—yet.`, asset: null, duration: 4, visual: 'Aurora' },
      { text: `Here is the exact number that just changed everything for ${subject}.`, asset: null, duration: 5, visual: 'Orbit' },
      { text: `And that is why experts say ${subject} will reshape 2027—what do you think?`, asset: null, duration: 4, visual: 'Neon waves' },
    ]);
    notify('Viral 3-beat US draft ready. Add a free Gemini key in Settings for AI scripts.');
  };

  const attach = (i, file) => {
    if (!file) return;
    files.current.push(file);
    setScenes(scenes.map((s, j) => (j === i ? { ...s, asset: file.name } : s)));
  };

  const preview = () => {
    if (playing) {
      clearInterval(timer.current);
      setPlaying(false);
      return;
    }
    setPlaying(true);
    let t = 0;
    timer.current = setInterval(() => {
      t += 0.2;
      if (t >= seconds) {
        clearInterval(timer.current);
        setPlaying(false);
        t = 0;
      }
      draw(t);
    }, 200);
  };

  const triggerCloud = async () => {
    const cfg = getCloudConfig();
    if (!cfg.ghOwner || !cfg.ghRepo || !cfg.ghToken) {
      notify('Connect your free GitHub repo & token in Settings first');
      if (openSettings) openSettings();
      return;
    }
    setCloudBusy(true);
    try {
      const res = await triggerCloudRender({
        topic: topic.trim(),
        channel,
        format,
        voice,
        upload: autoUpload,
        privacy,
      });
      setCloudLink(res.actionsUrl);
      notify('Cloud 1080p MP4 render started on GitHub Actions!');
      setTimeout(() => fetchCloudRuns().then(setRuns).catch(() => {}), 3500);
    } catch (e) {
      notify(e.message || 'Could not trigger cloud render');
    } finally {
      setCloudBusy(false);
    }
  };

  const renderLocal = async () => {
    if (!canvas.current || !window.MediaRecorder) {
      notify('Your browser does not support local WebM export. Use Cloud 1080p Render instead.');
      return;
    }
    setBusy(true);
    setDone('');
    setPct(0);
    const c = canvas.current;
    const stream = c.captureStream(30);
    const chunks = [];
    let rec;
    let audioEl = null;
    let audioCtx = null;
    let scoreTimer = null;
    try {
      if (music || scoreOn) {
        audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        const dest = audioCtx.createMediaStreamDestination();
        stream.addTrack(dest.stream.getAudioTracks()[0]);
        if (music) {
          audioEl = new Audio(URL.createObjectURL(music));
          audioEl.loop = true;
          const src = audioCtx.createMediaElementSource(audioEl);
          src.connect(dest);
          src.connect(audioCtx.destination);
          await audioCtx.resume();
          await audioEl.play();
        } else {
          const master = audioCtx.createGain();
          master.gain.value = 0.14;
          master.connect(dest);
          master.connect(audioCtx.destination);
          const chordSets = [
            [220, 261.63, 329.63],
            [196, 246.94, 293.66],
            [174.61, 220, 261.63],
            [196, 246.94, 329.63],
          ];
          const osc = [];
          chordSets[0].forEach((f, i) => {
            const o = audioCtx.createOscillator();
            const g = audioCtx.createGain();
            o.type = 'sine';
            o.frequency.value = f;
            g.gain.value = i === 0 ? 0.08 : 0.045;
            o.connect(g);
            g.connect(master);
            o.start();
            osc.push(o);
          });
          let ci = 0;
          scoreTimer = setInterval(() => {
            ci = (ci + 1) % chordSets.length;
            osc.forEach((o, i) => {
              o.frequency.setTargetAtTime(chordSets[ci][i], audioCtx.currentTime, 0.8);
            });
          }, 4000);
          await audioCtx.resume();
        }
      }
      rec = new MediaRecorder(stream, {
        mimeType: MediaRecorder.isTypeSupported('video/webm;codecs=vp9') ? 'video/webm;codecs=vp9' : 'video/webm',
      });
    } catch {
      setBusy(false);
      notify('Could not start local encoder. Use Cloud 1080p Render instead.');
      return;
    }

    rec.ondataavailable = (e) => {
      if (e.data.size) chunks.push(e.data);
    };
    rec.onstop = () => {
      if (scoreTimer) clearInterval(scoreTimer);
      if (audioEl) {
        audioEl.pause();
        URL.revokeObjectURL(audioEl.src);
      }
      if (audioCtx) audioCtx.close();
      const blob = new Blob(chunks, { type: 'video/webm' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `aetherstudio-us-${vertical ? 'short' : 'wide'}-${Date.now()}.webm`;
      a.click();
      setDone('Quick preview downloaded as WebM · ' + (blob.size / 1024 / 1024).toFixed(1) + ' MB');
      setBusy(false);
      setPct(100);
      notify('Local preview video downloaded');
    };

    rec.start(250);
    let t = 0;
    const step = 100;
    await draw(0);
    const interval = setInterval(async () => {
      t += step / 1000;
      await draw(t);
      setPct(Math.min(99, Math.round((t / Math.max(1, seconds)) * 100)));
      if (t >= seconds) {
        clearInterval(interval);
        rec.stop();
        stream.getTracks().forEach((x) => x.stop());
      }
    }, step);
  };

  return (
    <>
      <div className="welcome">
        <div>
          <div className="eyebrow">
            <span className="eyebrowdot" /> FREE CLOUD 1080P ENGINE + ON-PHONE STUDIO · US AUDIENCE
          </div>
          <h1>
            Video Studio <span>✳</span>
          </h1>
          <p>Render real 1080p MP4 videos with Kokoro-82M commercial US voices, Motion-Edit B-roll & retention banners for ₹0.</p>
        </div>
        <select className="formatselect" value={format} onChange={(e) => setFormat(e.target.value)}>
          <option>Shorts · 9:16</option>
          <option>Reels · 9:16</option>
          <option>YouTube · 16:9</option>
        </select>
      </div>

      {/* Free Cloud 1080p Autopilot Card */}
      <div className="cloudcard">
        <div className="cloudcardhead">
          <div className="insighticon">
            <Cloud size={18} />
          </div>
          <div>
            <b>Free Cloud 1080p MP4 Engine (GitHub Actions · ₹0)</b>
            <p>
              Runs 10-API Smart AI Router (Gemini · Groq · OpenRouter · Cloudflare) + Kokoro-82M Apache 2.0 US voiceover +
              Coverr/Unsplash/NASA Motion-Edit visuals + hook banners & progress bar while your phone sleeps.
            </p>
          </div>
        </div>

        <div className="cloudcontrols">
          <div>
            <label className="fieldlabel">US TOPIC (BLANK = AUTO-PICK #1 US TREND)</label>
            <input
              className="modalinput"
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="e.g. Why Nvidia is building AI factories in the US"
            />
          </div>
          <div>
            <label className="fieldlabel">CHANNEL BRAIN</label>
            <select className="modalinput" value={channel} onChange={(e) => setChannel(e.target.value)}>
              <option>Tech Briefing</option>
              <option>Money, Decoded</option>
              <option>Pixel Lore</option>
              <option>History, Unpacked</option>
            </select>
          </div>
          <div>
            <label className="fieldlabel">
              <Volume2 size={11} /> KOKORO-82M US VOICE (COMMERCIAL FREE)
            </label>
            <select className="modalinput" value={voice} onChange={(e) => setVoice(e.target.value)}>
              {US_VOICES.map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="fieldlabel">YOUTUBE UPLOAD MODE</label>
            <select
              className="modalinput"
              value={autoUpload ? privacy : 'artifact'}
              onChange={(e) => {
                if (e.target.value === 'artifact') {
                  setAutoUpload(false);
                } else {
                  setAutoUpload(true);
                  setPrivacy(e.target.value);
                }
              }}
            >
              <option value="artifact">Render MP4 Only (Download on Phone)</option>
              <option value="private">Auto-Upload to YouTube (Private Draft)</option>
              <option value="unlisted">Auto-Upload to YouTube (Unlisted)</option>
              <option value="public">Auto-Upload to YouTube (Public Live)</option>
            </select>
          </div>
        </div>

        <div className="cloudactions">
          <button className="renderbtn" disabled={cloudBusy} onClick={triggerCloud}>
            {cloudBusy ? (
              <>
                <LoaderCircle className="spin" size={16} /> Dispatching to Cloud Server…
              </>
            ) : (
              <>
                <Sparkles size={16} /> Generate Real 1080p US Video in Cloud (Free)
              </>
            )}
          </button>
          {cloudLink && (
            <a className="outlinebtn" href={cloudLink} target="_blank" rel="noreferrer">
              Open Cloud Progress <ExternalLink size={13} />
            </a>
          )}
        </div>

        {runs.length > 0 && (
          <div className="cloudruns">
            <small>RECENT CLOUD RENDERS</small>
            <div className="runlist">
              {runs.slice(0, 4).map((r) => (
                <a key={r.id} className="runchip" href={r.url} target="_blank" rel="noreferrer">
                  <span className={`rundot ${r.conclusion === 'success' ? 'ok' : r.status === 'in_progress' ? 'prog' : 'warn'}`} />
                  <b>Run #{r.runNumber}</b>
                  <span>{r.conclusion || r.status}</span>
                  <ExternalLink size={11} />
                </a>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Instant On-Phone Quick Video Builder */}
      <div className="buildergrid">
        <div className="editorpanel">
          <div className="buildersectionhead">
            <div>
              <h2>
                <Clapperboard size={16} /> On-Phone Quick Draft & Preview
              </h2>
              <p>Test hooks, upload custom images, or export a quick WebM right on your device.</p>
            </div>
            <button className="toolbtn" onClick={addScene}>
              <Plus size={14} /> Add scene
            </button>
          </div>

          <div className="localprompt">
            <input
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="US topic — e.g. Apple's hidden chip strategy"
            />
            <button className="outlinebtn" disabled={aiDrafting} onClick={makeScript}>
              {aiDrafting ? <LoaderCircle className="spin" size={13} /> : <Sparkles size={13} />}{' '}
              {aiDrafting ? 'Drafting…' : 'Draft US scenes'}
            </button>
            <small>Uses your free Gemini key if set in Settings, or instant US viral template</small>
          </div>

          <div className="scenelist">
            {scenes.map((s, i) => (
              <div className="editorscene" key={i}>
                <div className="editornum">{String(i + 1).padStart(2, '0')}</div>
                <div className="sceneedit">
                  <textarea
                    value={s.text}
                    onChange={(e) => setScenes(scenes.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))}
                    placeholder="Write punchy US narration / caption…"
                  />
                  <div className="scenecontrols">
                    <label className="uploadmini">
                      <Upload size={12} />
                      {s.asset || 'Add image'}
                      <input type="file" accept="image/*" onChange={(e) => attach(i, e.target.files[0])} />
                    </label>
                    <select
                      className="visualselect"
                      value={s.visual || styles[i % 4]}
                      onChange={(e) => setScenes(scenes.map((x, j) => (j === i ? { ...x, visual: e.target.value } : x)))}
                    >
                      {styles.map((x) => (
                        <option key={x}>{x}</option>
                      ))}
                    </select>
                    <label className="duration">
                      <input
                        type="number"
                        min="2"
                        max="30"
                        value={s.duration}
                        onChange={(e) => setScenes(scenes.map((x, j) => (j === i ? { ...x, duration: e.target.value } : x)))}
                      />{' '}
                      sec
                    </label>
                    <button className="bare" aria-label="Remove scene" onClick={() => setScenes(scenes.filter((_, j) => j !== i))}>
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>

          <div className="musicbox">
            <div className="musicicon">
              <Music2 size={17} />
            </div>
            <div>
              <b>Background audio (local preview)</b>
              <small>{music?.name || 'Original ambient score · generated in browser'}</small>
            </div>
            <label className="outlinebtn">
              {music ? 'Replace' : 'Choose audio'}
              <input type="file" accept="audio/*" onChange={(e) => setMusic(e.target.files[0])} />
            </label>
            <button className={'switch ' + (scoreOn ? 'on' : '')} aria-label="Toggle original score" onClick={() => setScoreOn(!scoreOn)}>
              <i />
            </button>
          </div>

          <div className="localnote">
            <AlertCircle size={14} />
            <span>
              For real AI narration, HD copyright-free stock video clips, viral word-by-word captions, and YouTube
              auto-upload, use the <b>Free Cloud 1080p MP4 Engine</b> above.
            </span>
          </div>

          <button className="outlinebtn full" disabled={busy || !scenes.length} onClick={renderLocal}>
            {busy ? (
              <>
                <LoaderCircle className="spin" size={16} /> Exporting local WebM… {pct}%
              </>
            ) : (
              <>
                <Film size={16} /> Export quick local preview (WebM)
              </>
            )}
          </button>
          {busy && (
            <div className="renderbar">
              <i style={{ width: pct + '%' }} />
            </div>
          )}
          {done && (
            <div className="done">
              <CheckCircle2 size={16} />
              {done}
            </div>
          )}
        </div>

        <div className="previewpanel">
          <div className="previewtop">
            <div>
              <b>Live preview</b>
              <small>
                {format} · {Math.ceil(seconds)} sec
              </small>
            </div>
            <button className="previewplay" onClick={preview}>
              {playing ? <Pause size={14} /> : <Play size={14} fill="currentColor" />}
              {playing ? 'Pause' : 'Preview'}
            </button>
          </div>
          <div className={'previewstage ' + (vertical ? 'verticalstage' : '')}>
            <canvas ref={canvas} width={W} height={H} />
          </div>
          <div className="previewfoot">
            <span>
              <span className="greenpoint" /> Preview updates live
            </span>
            <span>
              {scenes.length} scenes · {Math.ceil(seconds)} sec
            </span>
          </div>
          <div className="whatworks">
            <b>Cloud 1080p Engine includes</b>
            <span>
              <CheckCircle2 size={13} /> 10-API Smart AI Router (Gemini · Groq · OpenRouter · Cloudflare)
            </span>
            <span>
              <CheckCircle2 size={13} /> Kokoro-82M Apache 2.0 Commercial American Voices
            </span>
            <span>
              <CheckCircle2 size={13} /> Coverr Motion Clips + Unsplash · NASA · Wikimedia HD
            </span>
            <span>
              <CheckCircle2 size={13} /> Hook/Re-Hook Banners, StatPop Callouts & Live Progress Bar
            </span>
            <span>
              <CheckCircle2 size={13} /> YouTube Data API v3 Upload (en-US Metadata)
            </span>
          </div>
        </div>
      </div>
    </>
  );
}
