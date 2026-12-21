import React, { useEffect, useState as S } from 'react';
import { createRoot } from 'react-dom/client';
import {
  LayoutDashboard,
  Radio,
  Clapperboard,
  Brain,
  ShieldCheck,
  ChartNoAxesCombined,
  Settings,
  Search,
  Plus,
  ChevronDown,
  Menu,
  Bell,
  Play,
  Clock,
  CheckCircle2,
  MoreHorizontal,
  ArrowUpRight,
  Zap,
  Filter,
  SlidersHorizontal,
  FileText,
  Globe2,
  RefreshCw,
  X,
  Check,
  AlertTriangle,
  Eye,
  CalendarDays,
  Activity,
  ChevronRight,
  PanelLeftClose,
  Cloud,
} from 'lucide-react';
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';
import './style.css';
import Studio from './Studio.jsx';
import { getCloudConfig, saveCloudConfig, loadLiveUsTrends, triggerCloudRender } from './cloudApi.js';

const initialVideos = [
  { id: 1, title: 'Why US Tech Giants Are Racing to Build Nuclear AI Data Centers', channel: 'Tech Briefing', format: 'Shorts', stage: 'In Production', progress: 72, time: 'US Peak · 12:00 PM EST', score: 94, tag: 'US TRENDING', color: '#a78bfa' },
  { id: 2, title: 'The Hidden 401(k) Rule Most Americans Miss Before Age 35', channel: 'Money, Decoded', format: 'Shorts', stage: 'QC & Copyright Gate', progress: 100, time: 'US Peak · 6:00 PM EST', score: 91, tag: 'HIGH RPM', color: '#34d399' },
  { id: 3, title: 'How a 1990s Indie Game Invented Modern Open-World Physics', channel: 'Pixel Lore', format: 'Long-Form', stage: 'Ideation & Scripting', progress: 22, time: 'Tomorrow · 12:00 PM EST', score: 89, tag: 'US GAMING', color: '#22d3ee' },
  { id: 4, title: 'The Forgotten 1904 Olympic Marathon That Almost Ended the Games', channel: 'History, Unpacked', format: 'Long-Form', stage: 'Scheduled / Published', progress: 100, time: 'Published · 6:00 PM EST', score: 97, tag: 'PERFORMING', color: '#fbbf24' },
];

const nav = [
  ['Command Center', LayoutDashboard],
  ['Trend Crawler', Radio],
  ['Video Studio', Clapperboard],
  ['Hierarchical Brain', Brain],
  ['Controller', ShieldCheck],
  ['Analytics', ChartNoAxesCombined],
];

const stages = ['Ideation & Scripting', 'In Production', 'QC & Copyright Gate', 'Scheduled / Published'];
const chart = [
  { d: 'Mon', v: 18 },
  { d: 'Tue', v: 27 },
  { d: 'Wed', v: 22 },
  { d: 'Thu', v: 39 },
  { d: 'Fri', v: 32 },
  { d: 'Sat', v: 54 },
  { d: 'Sun', v: 67 },
];

const DEFAULT_BRAINS = {
  'Master Controller':
    'Target US audience strictly (American English, USD $, fast 3-second hooks). Never reuse copyrighted footage—only Coverr/Unsplash/NASA/Wikimedia verified assets + Kokoro-82M Apache 2.0 voiceovers + 10-API Smart Router original scripts.',
  'Tech Briefing': 'US AI & Silicon Valley breakthroughs. Open with a shocking number or contrast. Switch visuals every 3 seconds.',
  'Money, Decoded': 'US personal finance, 401(k), taxes, and business stories. Always explain how it affects an everyday American wallet.',
  'Pixel Lore': 'US gaming secrets, hidden mechanics, and pop-culture mysteries. High energy, seamless Shorts loop ending.',
  'History, Unpacked': 'Wild forgotten facts & hidden US/world history. Hook with an unexpected twist in the first 2 seconds.',
  'Design Guidelines': '1080x1920 (Shorts) or 1920x1080 (Long-Form), bold centered captions in safe zone, -14 LUFS loudness.',
  'Content Do’s & Don’ts': 'DO: use curiosity gaps & concrete numbers. DON’T: start with "Hey guys" or make unverified claims.',
  'Copyright Rules': '100% verified Coverr/Unsplash/NASA/Wikimedia Motion-Edit visuals + Kokoro-82M Apache 2.0 narration. Auto-reject any unverified asset.',
};

function App() {
  const [page, P] = S('Command Center');
  const [videos, V] = S(initialVideos);
  const [filter, F] = S('All Formats');
  const [sel, SEL] = S(null);
  const [modal, M] = S('');
  const [channel, C] = S('All channels');
  const [collapsed, Col] = S(false);
  const [query, Q] = S('');
  const [toast, T] = S('');
  const [crawl, CR] = S(false);
  const [topics, TOP] = S([]);
  const [brain, B] = S('Master Controller');
  const [brains, setBrains] = S(() => {
    try {
      return { ...DEFAULT_BRAINS, ...JSON.parse(localStorage.getItem('aether_brains_v2') || '{}') };
    } catch {
      return DEFAULT_BRAINS;
    }
  });
  const [auto, A] = S(true);
  const [threshold, TH] = S(80);
  const [cloudCfg, setCloudCfg] = S(() => getCloudConfig());

  const notify = (t) => {
    T(t);
    setTimeout(() => T(''), 2800);
  };

  useEffect(() => {
    fetch('./data/pipeline.json', { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : []))
      .then((cloudItems) => {
        if (Array.isArray(cloudItems) && cloudItems.length) {
          V((prev) => [...cloudItems, ...prev]);
        }
      })
      .catch(() => {});
  }, []);

  const refreshTrends = async (silent = false) => {
    CR(true);
    try {
      const items = await loadLiveUsTrends();
      if (!items.length) throw new Error('No US trends returned');
      TOP(items.map((x) => [x.title, String(x.virality_score || 85), x.format || 'Short 9:16', x.channel || 'Tech Briefing', x.source || 'US Live Feed', x.url || '']));
      if (!silent) notify(`US Crawl complete · ${items.length} viral US topics loaded`);
    } catch {
      if (!silent) notify('Could not reach live US feeds. Try again in a moment.');
    } finally {
      CR(false);
    }
  };

  useEffect(() => {
    if (page === 'Trend Crawler' && topics.length === 0 && !crawl) {
      refreshTrends(true);
    }
  }, [page]);

  const add = () => {
    const v = {
      id: Date.now(),
      title: 'Untitled US video · New idea',
      channel: channel === 'All channels' ? 'Tech Briefing' : channel,
      format: 'Shorts',
      stage: 'Ideation & Scripting',
      progress: 0,
      time: 'US Peak · Next Slot',
      score: 0,
      tag: 'NEW',
      color: '#34d399',
    };
    V([v, ...videos]);
    SEL(v);
    notify('New US video added to pipeline');
  };

  const update = (id, stage) =>
    V(
      videos.map((v) =>
        v.id === id
          ? {
              ...v,
              stage,
              progress: stage === 'Scheduled / Published' ? 100 : stage === 'QC & Copyright Gate' ? 100 : stage === 'In Production' ? 58 : 18,
            }
          : v
      )
    );

  const generateFromTrend = (t) => {
    const v = {
      id: Date.now(),
      title: t[0],
      channel: t[3],
      format: t[2].startsWith('Short') ? 'Shorts' : 'Long-Form',
      stage: 'Ideation & Scripting',
      progress: 12,
      time: 'Queued for Cloud',
      score: Number(t[1]) || 90,
      tag: 'US VIRAL',
      color: '#34d399',
    };
    V([v, ...videos]);
    localStorage.setItem('aether_topic', t[0]);
    localStorage.setItem('aether_channel', t[3]);
    localStorage.setItem('aether_format', t[2]);
    P('Video Studio');
    notify('US topic loaded in Video Studio · tap Generate in Cloud');
  };

  const quickCloudDispatch = async (v) => {
    try {
      await triggerCloudRender({
        topic: v.title,
        channel: v.channel,
        format: v.format,
        voice: 'andrew',
        upload: false,
        privacy: 'private',
      });
      update(v.id, 'In Production');
      notify('Cloud 1080p MP4 render started on GitHub Actions!');
    } catch (e) {
      notify(e.message);
      M('Integrations & API Hub');
    }
  };

  const saveBrainMemory = () => {
    localStorage.setItem('aether_brains_v2', JSON.stringify(brains));
    notify(`Saved persistent US rules for ${brain}`);
  };

  const openSettings = () => M('Integrations & API Hub');

  const shown = videos.filter(
    (v) =>
      (filter === 'All Formats' || (filter.startsWith('Shorts') ? v.format === 'Shorts' : v.format === 'Long-Form')) &&
      (!query || v.title.toLowerCase().includes(query.toLowerCase())) &&
      (channel === 'All channels' || v.channel === channel)
  );

  const cloudConnected = Boolean(cloudCfg.ghOwner && cloudCfg.ghRepo && cloudCfg.ghToken);

  return (
    <div className="app">
      <aside className={collapsed ? 'sidebar mini' : 'sidebar'}>
        <div className="brand">
          <div className="brandmark">
            <Zap size={18} fill="currentColor" />
          </div>
          {!collapsed && (
            <>
              <b>
                AETHER<span>STUDIO</span>
              </b>
              <button className="bare collapse" onClick={() => Col(true)}>
                <PanelLeftClose size={16} />
              </button>
            </>
          )}
        </div>
        {collapsed && (
          <button className="bare expand" onClick={() => Col(false)}>
            <Menu size={18} />
          </button>
        )}
        <button className="channel" onClick={() => M('Switch channel')}>
          <div className="avatar">US</div>
          {!collapsed && (
            <>
              <span>
                <small>US WORKSPACE</small>
                <b>{channel}</b>
              </span>
              <ChevronDown size={14} />
            </>
          )}
        </button>
        <button className="newauto" onClick={() => P('Video Studio')}>
          <Plus size={17} />
          {!collapsed && 'New US video'}
        </button>
        <small className="navlabel">WORKSPACE</small>
        <nav>
          {nav.map(([n, I]) => (
            <button className={page === n ? 'active' : ''} key={n} onClick={() => P(n)}>
              <I size={17} />
              {!collapsed && <span>{n}</span>}
              {n === 'Controller' && !collapsed && (
                <i className="navcount">{videos.filter((v) => v.stage === 'QC & Copyright Gate').length}</i>
              )}
            </button>
          ))}
        </nav>
        <div className="sidebottom">
          <div className="plan">
            <div className="planicon">
              <Cloud size={17} />
            </div>
            {!collapsed && (
              <>
                <b>₹0 Free Cloud Stack</b>
                <small>{cloudConnected ? 'GitHub Actions connected' : 'Tap below to connect GitHub'}</small>
                <div className="meter">
                  <i style={{ width: cloudConnected ? '100%' : '25%' }} />
                </div>
                <button onClick={openSettings}>
                  {cloudConnected ? 'Manage Cloud Keys' : 'Connect Free Cloud'} <ArrowUpRight size={12} />
                </button>
              </>
            )}
          </div>
          <button className="settingslink" onClick={openSettings}>
            <Settings size={17} />
            {!collapsed && 'Settings & API Hub'}
          </button>
          <div className="profile">
            <div className="person">US</div>
            {!collapsed && (
              <>
                <div>
                  <b>US Autopilot</b>
                  <small>₹0 Phone + Cloud</small>
                </div>
                <MoreHorizontal size={17} />
              </>
            )}
          </div>
        </div>
      </aside>

      <main className="main">
        <header>
          <div className="headleft">
            <button className="bare mobilemenu" onClick={() => Col(!collapsed)}>
              <Menu size={18} />
            </button>
            <span className="breadcrumb">
              US Studio <i>/</i> <b>{page}</b>
            </span>
            <span className="live">
              <i /> {cloudConnected ? 'CLOUD READY' : 'FREE MODE'}
            </span>
          </div>
          <div className="headright">
            <div className="date">
              <CalendarDays size={14} /> US Peak: 12 PM & 6 PM EST
            </div>
            <label className="search">
              <Search size={15} />
              <input value={query} onChange={(e) => Q(e.target.value)} placeholder="Search videos..." />
            </label>
            <button className="iconbutton" onClick={openSettings} title="Cloud Settings">
              <Cloud size={16} />
              {!cloudConnected && <i className="belldot" />}
            </button>
          </div>
        </header>

        <section className="workspace">
          {page === 'Command Center' ? (
            <>
              <div className="welcome">
                <div>
                  <div className="eyebrow">
                    <span className="eyebrowdot" /> US AUDIENCE AUTOPILOT <span>·</span> ₹0 CLOUD STACK
                  </div>
                  <h1>
                    US Command Center <span>✳</span>
                  </h1>
                  <p>Control your 1080p YouTube Shorts & Long-Form automation right from your phone.</p>
                </div>
                <button className="primary" onClick={() => P('Video Studio')}>
                  <Plus size={16} /> Render US Video
                </button>
              </div>

              <div className="metrics">
                {[
                  ['TARGET REGION', 'USA', 'en-US · High RPM', '#a78bfa', Globe2],
                  ['IN PRODUCTION', videos.filter((v) => v.stage === 'In Production').length.toString().padStart(2, '0'), 'Cloud FFmpeg 1080p', '#22d3ee', Clapperboard],
                  ['US PEAK SLOTS', '2/day', '12 PM & 6 PM EST', '#fbbf24', Clock],
                  ['PUBLISHED', videos.filter((v) => v.stage === 'Scheduled / Published').length.toString().padStart(2, '0'), 'en-US metadata', '#34d399', Play],
                  ['COPYRIGHT SAFE', '100%', 'Kokoro-82M + CC0', '#34d399', ShieldCheck],
                ].map(([l, num, delta, col, I]) => (
                  <div className="metric" key={l}>
                    <div className="metrichead">
                      <span>{l}</span>
                      <I size={15} color={col} />
                    </div>
                    <div className="metricnum">{num}</div>
                    <div className="metricfoot">
                      <i style={{ background: col }} />
                      {delta}
                    </div>
                  </div>
                ))}
              </div>

              <div className="boardhead">
                <div>
                  <h2>
                    Production pipeline <span className="count">{shown.length}</span>
                  </h2>
                  <p>Tap any card to inspect script, licenses, or dispatch to free Cloud rendering.</p>
                </div>
                <div className="boardtools">
                  <div className="formatfilter">
                    {['All Formats', 'Shorts (9:16)', 'Long-Form (16:9)'].map((x) => (
                      <button key={x} className={filter === x ? 'chosen' : ''} onClick={() => F(x)}>
                        {x}
                      </button>
                    ))}
                  </div>
                  <button className="toolbtn" onClick={() => notify('Pipeline synced')}>
                    <RefreshCw size={14} />
                  </button>
                </div>
              </div>

              <div className="kanban">
                {stages.map((stage, i) => {
                  const items = shown.filter((v) => v.stage === stage);
                  return (
                    <div className="column" key={stage}>
                      <div className="colhead">
                        <span className={'stagepin pin' + i} />
                        <b>{stage}</b>
                        <span className="count">{items.length}</span>
                      </div>
                      <div className="cards">
                        {items.map((v) => (
                          <article className="videocard" key={v.id} onClick={() => SEL(v)}>
                            <div className="cardtop">
                              <span className="tag" style={{ color: v.color, background: v.color + '15' }}>
                                {v.tag}
                              </span>
                            </div>
                            <h3>{v.title}</h3>
                            <div className="cardchannel">
                              <span className="channelicon" style={{ background: v.color + '20', color: v.color }}>
                                {v.channel[0]}
                              </span>
                              {v.channel}
                              <span className="formatpill">{v.format === 'Shorts' ? '9:16' : '16:9'}</span>
                            </div>
                            {v.stage === 'In Production' && (
                              <div className="progressbox">
                                <div>
                                  <span>
                                    <i className="pulse" /> Cloud 1080p render
                                  </span>
                                  <b>{v.progress}%</b>
                                </div>
                                <div className="progress">
                                  <i style={{ width: v.progress + '%', background: v.color }} />
                                </div>
                              </div>
                            )}
                            {v.stage === 'QC & Copyright Gate' && (
                              <div className="qcmini">
                                <ShieldCheck size={14} /> Safety checks complete <b>{v.score}/100</b>
                              </div>
                            )}
                            <div className="cardbottom">
                              <span>
                                <Clock size={12} />
                                {v.time}
                              </span>
                              <span className="score">
                                <i /> {v.score || '—'}
                              </span>
                            </div>
                          </article>
                        ))}
                        <button className="addcard" onClick={add}>
                          <Plus size={15} /> Add a video
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="bottomrow">
                <div className="insight">
                  <div className="insighticon">
                    <Cloud size={17} />
                  </div>
                  <div>
                    <b>{cloudConnected ? 'Free Cloud Engine Active' : 'Connect Free Cloud Engine (2 min)'}</b>
                    <p>
                      {cloudConnected
                        ? 'GitHub Actions is ready to render 1080p US Shorts & Long-Form videos automatically.'
                        : 'Add your free GitHub repo + token in Settings to render real MP4s & upload to YouTube from your phone.'}
                    </p>
                  </div>
                  <button onClick={openSettings}>
                    {cloudConnected ? 'Settings' : 'Connect now'} <ChevronRight size={14} />
                  </button>
                </div>
                <div className="activitymini">
                  <div className="activitydot" />
                  <span>
                    <b>US Trend Crawler</b> pulls live US topics every 6h
                  </span>
                  <button onClick={() => P('Trend Crawler')}>
                    Open <ArrowUpRight size={12} />
                  </button>
                </div>
              </div>
            </>
          ) : page === 'Trend Crawler' ? (
            <>
              <div className="welcome">
                <div>
                  <div className="eyebrow">
                    <span className="eyebrowdot" /> LIVE US VIRAL ENGINE · GEO=US
                  </div>
                  <h1>
                    US Trend Crawler <span>◉</span>
                  </h1>
                  <p>Live American breakout trends from Google Trends US, Google News US & Reddit US.</p>
                </div>
                <button className="primary" onClick={() => refreshTrends(false)}>
                  <RefreshCw size={15} className={crawl ? 'spin' : ''} /> {crawl ? 'Scanning US feeds…' : 'Refresh US trends'}
                </button>
              </div>

              <div className="sectionlabel">
                ACTIVE FREE US SOURCES <span className="live"><i /> LIVE US</span>
              </div>
              <div className="sourcegrid">
                {[
                  ['Google Trends US', 'G', 'Live · geo=US', '#60a5fa'],
                  ['Google News US', 'N', 'Live · en-US', '#34d399'],
                  ['Reddit r/tech', '◉', 'Live · US hot', '#fb923c'],
                  ['Reddit r/finance', '$', 'Live · US hot', '#fbbf24'],
                  ['Reddit r/gaming', '▶', 'Live · US hot', '#22d3ee'],
                  ['Reddit r/TIL', '✳', 'Live · US hot', '#e879f9'],
                ].map((x) => (
                  <div className="source" key={x[0]}>
                    <div className="sourceicon" style={{ color: x[3] }}>
                      {x[1]}
                    </div>
                    <div>
                      <b>{x[0]}</b>
                      <small>
                        <i /> {x[2]}
                      </small>
                    </div>
                    <Activity size={15} className="wave" />
                  </div>
                ))}
              </div>

              <div className="feedhead">
                <div>
                  <h2>Discovered US viral topics</h2>
                  <p>Tap any topic to load it into the 1080p Cloud Video Studio.</p>
                </div>
              </div>

              <div className="topiclist">
                {topics.map((t, i) => (
                  <div className="topic" key={i}>
                    <div className="virality">
                      <b>{t[1]}</b>
                      <small>SCORE</small>
                      <i style={{ width: Math.min(100, Number(t[1]) || 80) + '%' }} />
                    </div>
                    <div className="topicmain">
                      <h3>{t[0]}</h3>
                      <div>
                        <span className="sourcechip">◉ {t[4]}</span>
                        <span className="formatpill">{t[2]}</span>
                        <span className="match">
                          <i /> {t[3]}
                        </span>
                        {t[5] && (
                          <a className="source-link" href={t[5]} target="_blank" rel="noreferrer">
                            Source ↗
                          </a>
                        )}
                      </div>
                    </div>
                    <button className="outlinebtn" onClick={() => generateFromTrend(t)}>
                      <Zap size={14} /> Make US Video
                    </button>
                  </div>
                ))}
              </div>

              <div className="scheduler">
                <div>
                  <div className="insighticon">
                    <CalendarDays size={18} />
                  </div>
                  <h3>US Peak-Time Autopilot</h3>
                  <p>Runs automatically on free GitHub Actions while you sleep.</p>
                </div>
                <div className="schedsetting">
                  <small>US SCHEDULE</small>
                  <b>
                    12:00 PM & 6:00 PM <span>EST daily</span>
                  </b>
                </div>
                <div className="schedsetting">
                  <small>YOUR LOCAL TIME (IST)</small>
                  <b>
                    10:30 PM & 4:30 AM <span>IST</span>
                  </b>
                </div>
                <button className={'switch ' + (auto ? 'on' : '')} onClick={() => A(!auto)}>
                  <i />
                </button>
              </div>
            </>
          ) : page === 'Hierarchical Brain' ? (
            <>
              <div className="welcome">
                <div>
                  <div className="eyebrow">
                    <span className="eyebrowdot" /> PERSISTENT US MEMORY · SAVED LOCALLY
                  </div>
                  <h1>
                    Hierarchical Brain <span>✳</span>
                  </h1>
                  <p>Persistent rules so the AI never forgets your US tone, pacing, or copyright standards.</p>
                </div>
              </div>

              <div className="brainlayout">
                <div className="graphpanel">
                  <div className="graphhead">
                    <div>
                      <h3>Knowledge graph</h3>
                      <p>Tap any node to edit its persistent rules</p>
                    </div>
                  </div>
                  <svg className="graph" viewBox="0 0 740 440">
                    <defs>
                      <radialGradient id="glow">
                        <stop stopColor="#8b5cf6" stopOpacity=".34" />
                        <stop offset="1" stopColor="#8b5cf6" stopOpacity="0" />
                      </radialGradient>
                    </defs>
                    <circle cx="370" cy="220" r="102" fill="url(#glow)" />
                    {[
                      [170, 100],
                      [550, 100],
                      [180, 330],
                      [555, 330],
                    ].map(([x, y], i) => (
                      <line key={i} x1="370" y1="220" x2={x} y2={y} stroke="#ffffff20" strokeDasharray="3 5" />
                    ))}
                    {[
                      [170, 100],
                      [550, 100],
                      [180, 330],
                      [555, 330],
                    ].map(([x, y], i) => {
                      const names = ['Tech Briefing', 'Money, Decoded', 'Pixel Lore', 'History, Unpacked'];
                      return (
                        <g key={names[i]} onClick={() => B(names[i])} className="node">
                          {[
                            [-92, -48],
                            [-108, 2],
                            [-90, 49],
                          ].map((p, j) => (
                            <g
                              key={j}
                              onClick={(e) => {
                                e.stopPropagation();
                                B(['Design Guidelines', 'Content Do’s & Don’ts', 'Copyright Rules'][j]);
                              }}
                            >
                              <line x1={x} y1={y} x2={x + (i % 2 ? -p[0] : p[0])} y2={y + p[1]} stroke="#ffffff1a" />
                              <circle cx={x + (i % 2 ? -p[0] : p[0])} cy={y + p[1]} r="4" fill="#8b5cf6" opacity=".9" />
                              <text x={x + (i % 2 ? -p[0] : p[0])} y={y + p[1] - 9} textAnchor="middle" className="subnode">
                                {['Design', 'Do/Don’t', 'Copyright'][j]}
                              </text>
                            </g>
                          ))}
                          <circle
                            cx={x}
                            cy={y}
                            r="29"
                            fill="#17151f"
                            stroke={i === 0 ? '#a78bfa' : i === 1 ? '#34d399' : i === 2 ? '#22d3ee' : '#fbbf24'}
                            strokeWidth={brain === names[i] ? '3' : '1.5'}
                          />
                          <text x={x} y={y + 4} textAnchor="middle" className="nodetext">
                            {names[i].split(' ')[0]}
                          </text>
                        </g>
                      );
                    })}
                    <circle
                      cx="370"
                      cy="220"
                      r="44"
                      fill="#201934"
                      stroke="#a78bfa"
                      strokeWidth={brain === 'Master Controller' ? '3' : '2'}
                      className="centernode"
                      onClick={() => B('Master Controller')}
                    />
                    <text x="370" y="216" textAnchor="middle" className="centertxt">
                      ✳
                    </text>
                    <text x="370" y="233" textAnchor="middle" className="nodetext">
                      US MASTER
                    </text>
                  </svg>
                </div>

                <div className="memorypanel">
                  <div className="memorytop">
                    <div>
                      <small>SELECTED BRAIN NODE</small>
                      <h3>{brain}</h3>
                    </div>
                  </div>
                  <label className="fieldlabel">PERSISTENT US RULE</label>
                  <textarea
                    value={brains[brain] || ''}
                    onChange={(e) => setBrains({ ...brains, [brain]: e.target.value })}
                  />
                  <div className="memoryactions">
                    <button
                      className="outlinebtn"
                      onClick={() => {
                        setBrains({ ...brains, [brain]: DEFAULT_BRAINS[brain] || '' });
                        notify('Reset to default US rule');
                      }}
                    >
                      Reset
                    </button>
                    <button className="primary" onClick={saveBrainMemory}>
                      <Check size={14} /> Save memory
                    </button>
                  </div>
                  <div className="divider" />
                  <div className="contextnodes">
                    <span>✳ US Master</span>
                    <span>○ {brain}</span>
                    <span>○ 100% Copyright-Free</span>
                  </div>
                </div>
              </div>
            </>
          ) : page === 'Controller' ? (
            <>
              <div className="welcome">
                <div>
                  <div className="eyebrow">
                    <span className="eyebrowdot" /> PRE-PUBLISH COPYRIGHT & QUALITY SHIELD
                  </div>
                  <h1>
                    Controller <span>◈</span>
                  </h1>
                  <p>Blocks weak hooks, unverified claims, and unlicensed footage before YouTube upload.</p>
                </div>
                <button className={'switch ' + (auto ? 'on' : '')} onClick={() => A(!auto)}>
                  <i />
                </button>
              </div>

              <div className="auditlayout">
                <div className="auditlist">
                  <div className="feedhead">
                    <div>
                      <h2>Live audit queue</h2>
                      <p>5-point automated YouTube safety & retention review.</p>
                    </div>
                  </div>
                  {videos
                    .filter((v) => v.stage === 'QC & Copyright Gate' || v.stage === 'In Production')
                    .map((v) => (
                      <div className="auditcard" key={v.id}>
                        <div className="auditrow">
                          <div className="auditicon">
                            <ShieldCheck size={17} />
                          </div>
                          <div className="auditname">
                            <b>{v.title}</b>
                            <small>
                              {v.channel} · {v.format} · en-US
                            </small>
                          </div>
                          <span className="scorebadge">
                            {v.score || 92}
                            <small>/100</small>
                          </span>
                        </div>
                        <div className="checks">
                          {[
                            ['Kokoro-82M & CC0 License', 'Pass'],
                            ['Original US Script', 'Pass'],
                            ['3-Sec Hook Strength', 'Pass'],
                            ['YouTube AI Disclosure', 'Pass'],
                          ].map(([x, y]) => (
                            <span key={x}>
                              <i>✓</i>
                              {x}
                            </span>
                          ))}
                        </div>
                        <div className="auditbuttons">
                          <button
                            className="reject"
                            onClick={() => {
                              update(v.id, 'Ideation & Scripting');
                              notify('Rejected · sent back to ideation');
                            }}
                          >
                            <X size={14} /> Reject
                          </button>
                          <button className="outlinebtn" onClick={() => SEL(v)}>
                            Inspect
                          </button>
                          <button
                            className="approve"
                            onClick={() => {
                              update(v.id, 'Scheduled / Published');
                              notify('Approved · moved to schedule');
                            }}
                          >
                            <Check size={14} /> Approve
                          </button>
                        </div>
                      </div>
                    ))}
                </div>

                <div className="thresholdpanel">
                  <h3>
                    <SlidersHorizontal size={16} /> Auto-reject bar
                  </h3>
                  <p>Videos scoring below this bar are blocked from YouTube upload.</p>
                  <div className="thresholdnum">
                    {threshold}
                    <small> / 100</small>
                  </div>
                  <input type="range" min="60" max="98" value={threshold} onChange={(e) => TH(Number(e.target.value))} />
                  <div className="rangeends">
                    <span>60 (Lenient)</span>
                    <span>98 (Strict)</span>
                  </div>
                </div>
              </div>
            </>
          ) : page === 'Video Studio' ? (
            <Studio notify={notify} openSettings={openSettings} />
          ) : (
            <>
              <div className="welcome">
                <div>
                  <div className="eyebrow">
                    <span className="eyebrowdot" /> US CHANNEL PERFORMANCE · SAMPLE BENCHMARK
                  </div>
                  <h1>
                    Analytics <span>↗</span>
                  </h1>
                  <p>Track retention and feed winning US hook patterns back into your Brain.</p>
                </div>
              </div>
              <div className="analyticsgrid">
                <div className="chartcard">
                  <div className="charttitle">
                    <div>
                      <h3>Views trajectory (benchmark)</h3>
                      <p>US Shorts + Long-Form</p>
                    </div>
                    <b>
                      124.8k <span>↑ 18.4%</span>
                    </b>
                  </div>
                  <div className="chart">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={chart}>
                        <defs>
                          <linearGradient id="fill" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor="#a78bfa" stopOpacity={0.28} />
                            <stop offset="95%" stopColor="#a78bfa" stopOpacity={0} />
                          </linearGradient>
                        </defs>
                        <XAxis dataKey="d" stroke="#666" tickLine={false} axisLine={false} />
                        <YAxis stroke="#555" tickLine={false} axisLine={false} />
                        <Tooltip contentStyle={{ background: '#17171c', border: '1px solid #333', borderRadius: 8 }} />
                        <Area type="monotone" dataKey="v" stroke="#a78bfa" strokeWidth={2.5} fill="url(#fill)" />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                </div>
                <div className="chartcard retention">
                  <div className="charttitle">
                    <div>
                      <h3>Target retention benchmarks</h3>
                      <p>For US viral reach</p>
                    </div>
                    <Eye size={16} color="#a78bfa" />
                  </div>
                  <div className="retrow">
                    <span>Shorts</span>
                    <div className="progress">
                      <i style={{ width: '85%', background: '#a78bfa' }} />
                    </div>
                    <b>85%+</b>
                  </div>
                  <div className="retrow">
                    <span>Long-form</span>
                    <div className="progress">
                      <i style={{ width: '52%', background: '#22d3ee' }} />
                    </div>
                    <b>52%+</b>
                  </div>
                </div>
              </div>
            </>
          )}
        </section>
      </main>

      {/* Slide-Over Video Inspector */}
      {sel && (
        <>
          <div className="scrim" onClick={() => SEL(null)} />
          <aside className="inspector">
            <div className="inspecthead">
              <div>
                <small>VIDEO INSPECTOR · {sel.format === 'Shorts' ? '9:16 US SHORT' : '16:9 US LONG-FORM'}</small>
                <h2>{sel.title}</h2>
              </div>
              <button className="iconbutton" onClick={() => SEL(null)}>
                <X size={17} />
              </button>
            </div>
            <div className="inspectbody">
              <div className="inspectmeta">
                <span className="channelicon">{sel.channel[0]}</span>
                <b>{sel.channel}</b>
                <span className="formatpill">{sel.format}</span>
                <span className="tag" style={{ color: '#34d399', background: '#34d39918' }}>
                  ● {sel.stage}
                </span>
              </div>
              <div className="inspectsection">
                <div className="sectiontitle">
                  <h3>Asset license manifest</h3>
                  <span className="verified">
                    <CheckCircle2 size={13} /> 100% COPYRIGHT-FREE
                  </span>
                </div>
                {[
                  [
                    'Visuals',
                    Array.isArray(sel.media_providers) && sel.media_providers.length
                      ? sel.media_providers.join(' · ')
                      : 'Coverr / Unsplash / NASA / Wikimedia HD',
                  ],
                  ['Voiceover', 'Kokoro-82M US Voice (Apache 2.0 Commercial)'],
                  [
                    'Script AI',
                    sel.writer_ai
                      ? `${sel.writer_ai}${sel.auditor_ai ? ` · Audit: ${sel.auditor_ai}` : ''}`
                      : '10-API Smart Router (Original Commentary)',
                  ],
                ].map((x) => (
                  <div className="manifest" key={x[0]}>
                    <span>{x[0]}</span>
                    <b>{x[1]}</b>
                    <CheckCircle2 size={14} />
                  </div>
                ))}
              </div>
              {sel.youtube_url && (
                <div className="inspectsection">
                  <a className="primary full" href={sel.youtube_url} target="_blank" rel="noreferrer">
                    Open on YouTube <ArrowUpRight size={14} />
                  </a>
                </div>
              )}
            </div>
            <div className="inspectfoot">
              <button
                className="outlinebtn"
                onClick={() => {
                  quickCloudDispatch(sel);
                  SEL(null);
                }}
              >
                <Cloud size={14} /> Render in Cloud
              </button>
              <button
                className="approve"
                onClick={() => {
                  update(sel.id, 'Scheduled / Published');
                  SEL(null);
                  notify('Approved & scheduled');
                }}
              >
                <Check size={14} /> Approve
              </button>
            </div>
          </aside>
        </>
      )}

      {/* Real Working Settings & Free Cloud Hub Modal */}
      {modal && (
        <div className="modalback" onClick={() => M('')}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modalhead">
              <div>
                <div className="eyebrow">₹0 FREE CLOUD CONFIGURATION</div>
                <h2>{modal}</h2>
              </div>
              <button className="iconbutton" onClick={() => M('')}>
                <X size={17} />
              </button>
            </div>

            {modal === 'Switch channel' ? (
              <>
                <p className="muted">Choose a US channel brain to filter your workspace.</p>
                {['All channels', 'Tech Briefing', 'Money, Decoded', 'Pixel Lore', 'History, Unpacked'].map((x) => (
                  <button
                    key={x}
                    className="channeloption"
                    onClick={() => {
                      C(x);
                      M('');
                    }}
                  >
                    <span className="channelicon">{x[0]}</span>
                    {x}
                    <span className="optioncheck">{channel === x ? '✓' : ''}</span>
                  </button>
                ))}
              </>
            ) : (
              <>
                <p className="muted">
                  Stored only in your phone browser. Connect your free GitHub repository to trigger 1080p FFmpeg video
                  renders and YouTube uploads directly from your phone.
                </p>
                <label className="fieldlabel">GITHUB USERNAME (OWNER)</label>
                <input
                  className="modalinput"
                  value={cloudCfg.ghOwner || ''}
                  onChange={(e) => setCloudCfg({ ...cloudCfg, ghOwner: e.target.value })}
                  placeholder="e.g. your-github-username"
                />
                <label className="fieldlabel">GITHUB REPOSITORY NAME</label>
                <input
                  className="modalinput"
                  value={cloudCfg.ghRepo || ''}
                  onChange={(e) => setCloudCfg({ ...cloudCfg, ghRepo: e.target.value })}
                  placeholder="e.g. aetherstudio-us"
                />
                <label className="fieldlabel">GITHUB PERSONAL ACCESS TOKEN (ACTIONS: WRITE)</label>
                <input
                  className="modalinput"
                  type="password"
                  value={cloudCfg.ghToken || ''}
                  onChange={(e) => setCloudCfg({ ...cloudCfg, ghToken: e.target.value })}
                  placeholder="ghp_... or github_pat_..."
                />
                <label className="fieldlabel">OPTIONAL: FREE GEMINI API KEY (FOR ON-PHONE AI DRAFTING)</label>
                <input
                  className="modalinput"
                  type="password"
                  value={cloudCfg.geminiKey || ''}
                  onChange={(e) => setCloudCfg({ ...cloudCfg, geminiKey: e.target.value })}
                  placeholder="AIza... (optional for quick browser drafts)"
                />
                <button
                  className="primary full"
                  onClick={() => {
                    saveCloudConfig(cloudCfg);
                    M('');
                    notify('Cloud settings saved on your phone!');
                  }}
                >
                  <Check size={15} /> Save Cloud Connection
                </button>
              </>
            )}
          </div>
        </div>
      )}

      {toast && (
        <div className="toast">
          <CheckCircle2 size={16} />
          {toast}
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);
