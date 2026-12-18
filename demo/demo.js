/* Fictional offline fixtures. This file never calls an API or reads a local feed. */
(function () {
  'use strict';
  var RealDate = window.Date;
  var instant = RealDate.parse('2026-01-14T14:42:00Z');
  window.Date = class extends RealDate {
    constructor() {
      var args = Array.prototype.slice.call(arguments);
      super(...(args.length ? args : [instant]));
    }
    static now() { return instant; }
  };
  var now = instant / 1000;
  window.HAL_CONFIG = Object.freeze(Object.assign({}, window.HAL_CONFIG, {
    name: 'Riley', timezone: 'UTC', defaultTheme: 'daily',
    daylight: {enabled: true, latitude: 51.4769, longitude: 0},
    ambientAfterSeconds: 86400
  }));
  localStorage.setItem('hal-dim', 'off');
  localStorage.setItem('hal-theme', 'daily');
  localStorage.setItem('hal-daily-v1', JSON.stringify({day:'2026-01-14', index:21,
    order:Array.from({length:42},(_,i)=>i)}));
  var items = [
    {text: '1. Review the project roadmap', priority: 1, done: false},
    {text: '2. Plan a weekend movie night', priority: 2, done: false},
    {text: '3. Water the plants', priority: 3, done: false},
    {text: '4. Read tomorrow’s briefing', priority: 4, done: false}
  ];
  var days = [];
  for (var index = 0; index < 7; index++) {
    var date = new RealDate(RealDate.UTC(2026, 0, 12 + index));
    var start = date.getTime() / 1000 + 9 * 3600;
    days.push({date: date.toISOString().slice(0, 10), working: index < 5,
      start: start, end: start + 8 * 3600,
      busy: index < 5 ? [{start: start, end: start + 3600},
                        {start: start + 6 * 3600, end: start + 6.5 * 3600}] : []});
  }
  var snapshot = {
    schema: 1, demo: true, collected_at: now, served_at: now, feed_stale: false,
    reminders: {available: true, unfinished: 4, completed: 0, items: items,
      raw: items.map(function (item) { return '[ ] ' + item.text; }).join('\n')},
    services: [
      {id: 'hal-discord', label: 'HAL', online: true, stale: false, state: 'running', uptime_seconds: 187200},
      {id: 'jellyfin', label: 'Jellyfin', online: true, stale: false, state: 'running', uptime_seconds: 446400}
    ],
    hal: {ready: true, activity: {state: 'working', active_count: 1, last_success_at: now - 180}},
    host: {uptime_seconds: 619200, cpu_percent:18, ram_used_gib:12.4, ram_total_gib:32,
      up_mbps:3.1, down_mbps:24, storage: [{label:'Server system',free_bytes:642*1073741824}]},
    work: {available: true, checked_at: now, timezone: 'UTC', days: days},
    codex: {available: true, checked_at: now, windows: [
      {used_percent: 31, window_minutes: 300, resets_at: now + 7920},
      {used_percent: 18, window_minutes: 10080, resets_at: now + 259200}
    ]},
    weather: {available: true, checked_at: now, observed_at: now - 60, location: 'Lakeview · Demo',
      temperature: 42, feels_like: 39, high: 46, low: 29, code: 2, rain_chance: 15, wind_mph: 8, unit: '°F'},
    news: {checked_at: now, items: [
      {source:'Sky Journal', title:'Observatory opens its image archive',
       summary:'The public can now browse 15 years of deep-space photography.',scene:0},
      {source:'City Gazette', title:'Night trains to run every 20 minutes',
       summary:'The new timetable starts on Friday and covers all three city lines.',scene:9},
      {source:'Field Notes', title:'Coastal trail reopens after repairs',
       summary:'Volunteers rebuilt two footbridges along the six-mile route.',scene:14},
      {source:'Arts Weekly', title:'Museum extends its evening hours',
       summary:'Admission to the permanent collection will be free on Thursdays.',scene:28}
    ].map((item,i)=>({...item,id:'example-'+i,checked_at:now,published_at:now-[720,1680,3900,7200][i]}))},
    portfolio: {available: true, checked_at: now - 30, equity: 10342.75, start: 10000,
      realized: 260.50, unrealized: 82.25, trades: 12, pending: 3, open: 2,
      state: "running", stale_marks: false, max_age: 180},
    teams: {configured: true, initialized: true, pending: false, last_received_at: now - 3600},
    alerts: [], outages: {available: true, checked_at: now, items: [], unavailable_sources: []}
  };
  var apps = [
    {package: 'org.jellyfin.androidtv', label: 'Jellyfin'},
    {package: 'com.google.android.youtube.tv', label: 'YouTube'},
    {package: 'com.tailscale.ipn', label: 'Tailscale'},
    {package: 'demo.settings', label: 'TV settings'}
  ];
  // Use the bundled scenery for offline story thumbnails.
  const thumbnails=Promise.all(snapshot.news.items.map(async item=>{
    const image=new Image();
    image.src='../web/assets/daily/'+item.scene+'.webp';
    await image.decode();
    const canvas=document.createElement('canvas');
    canvas.width=canvas.height=110;
    canvas.getContext('2d').drawImage(image,420,0,1080,1080,0,0,110,110);
    item.image=canvas.toDataURL('image/jpeg',.73);
  }));
  let timer, cycle=0;
  function showActivity(){
    const routes=[
      [['HAL','Server','Web'],['HAL','Server','Discord'],['Codex','Laptop','Obsidian'],
       ['Codex','Desktop','Tools'],['Codex','Desktop','Tests']],
      [['HAL','Server','Memory'],['Codex','Desktop','Development']],
      [['HAL','Laptop','Media'],['Codex','Desktop','Monitoring']],
      []
    ][cycle++%4];
    const signals=routes.map(([agent,device,tool])=>({agent,device,tool,at:now+cycle/1000}));
    window.receiveActivity(JSON.stringify({running:signals.length?['HAL','Codex']:[],signals}));
  }
  function publish() {
    window.receiveApps(JSON.stringify(apps));
    window.receiveSnapshot(JSON.stringify(snapshot), true);
    clearInterval(timer);
    showActivity();
    timer=setInterval(showActivity,4000);
  }
  function demoAction(action) { window.TV_DEMO_LAST_ACTION = action; }
  window.HALNative = {
    ready: () => thumbnails.then(publish), refresh: publish,
    launch: function (pkg) { demoAction(pkg); },
    settings: function () { demoAction('settings'); },
    accessibility: function () { demoAction('accessibility'); }
  };
  window.TV_DEMO = {snapshot: snapshot, publish: publish, fixedTime: instant};
}());
