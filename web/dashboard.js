(function () {
  'use strict';
  var config = window.HAL_CONFIG;
  var native = window.HALNative;
  var apps = [], snapshot = null, live = false, focusBeforeModal = null, newsIndex = 0;
  var lastInput = Date.now(), receivedAt = 0;
  var breakingSeen = [], breakingFocus = '', breakingUntil = 0, lastBreakingFlash = 0, dashboardVisible = true;
  try {var savedBreaking=JSON.parse(localStorage.getItem('hal-breaking-seen')||'[]');if(Array.isArray(savedBreaking))breakingSeen=savedBreaking.filter(function(key){return typeof key==='string';}).slice(-128);} catch(error) {}
  var $ = function (id) { return document.getElementById(id); };
  var overlay = $('overlay');
  var clockFormat = new Intl.DateTimeFormat('en-US', {timeZone:config.timezone,hour:'numeric',minute:'2-digit',hour12:true});
  var dateFormat = new Intl.DateTimeFormat('en-US', {timeZone:config.timezone,weekday:'long',month:'long',day:'numeric'});

  function text(tag, value, className) {
    var node = document.createElement(tag);
    node.textContent = value;
    if (className) node.className = className;
    return node;
  }
  function button(label, className, action) {
    var node = text('button', label, className);
    node.setAttribute('data-nav', '');
    node.onclick = action;
    return node;
  }
  function toast(message) {
    $('toast').textContent = message;
    $('toast').hidden = false;
    setTimeout(function () { $('toast').hidden = true; }, 3500);
  }
  function duration(seconds) {
    if (typeof seconds !== 'number') return 'Unavailable';
    var days = Math.floor(seconds / 86400), hours = Math.floor(seconds / 3600) % 24, minutes = Math.floor(seconds / 60) % 60;
    return days ? days + 'd ' + hours + 'h' : hours ? hours + 'h ' + minutes + 'm' : minutes + 'm';
  }
  function setFocus(node) { if (node) { node.focus({preventScroll:true}); if (!overlay.hidden) node.scrollIntoView({block:'nearest',inline:'nearest'}); } }
  function interaction() { document.body.classList.add('interacting'); lastInput = Date.now(); document.body.classList.remove('ambient'); }
  function modal(title, eyebrow) {
    focusBeforeModal = document.activeElement;
    $('overlayTitle').textContent = title;
    $('overlayEyebrow').textContent = eyebrow || 'TV LIVE DASHBOARD';
    $('overlayContent').replaceChildren();
    overlay.hidden = false;
    setFocus($('closeOverlay'));
    return $('overlayContent');
  }
  function closeModal() { overlay.hidden = true; setFocus(focusBeforeModal || $('firstApp')); }
  function launch(pkg) {
    if (!native) { toast('App shortcuts work on the TV.'); return; }
    if (!apps.some(function (app) { return app.package === pkg; })) { toast('This app is not available on this TV.'); return; }
    native.launch(pkg);
  }
  function allApps() {
    var content = modal('Your apps', 'MAKE YOURSELF AT HOME');
    if (!apps.length) { content.appendChild(text('p','Loading the TV app list…','empty-state')); return; }
    var grid = text('div','', 'app-grid');
    apps.forEach(function (app) {
      var node = button('', 'installed-app', function () { launch(app.package); });
      if (app.icon && app.icon.indexOf('data:image/png;base64,') === 0) {
        var icon = document.createElement('img'); icon.src = app.icon; icon.alt = ''; node.appendChild(icon);
      }
      node.appendChild(text('span',app.label)); grid.appendChild(node);
    });
    content.appendChild(grid);
    setFocus(grid.querySelector('button'));
  }
  function reminders() {
    var content = modal('All reminders', 'YOUR CURRENT LIST');
    var data = snapshot && snapshot.reminders;
    if (!data || !data.available) { content.appendChild(text('p','Your reminder file is unavailable.','empty-state')); return; }
    if (!isFresh()) content.appendChild(text('p','Showing the last received list. Reconnect to Server for updates.','offline-note'));
    var pre = text('pre',data.raw || '(Your reminder file is empty.)','reminder-file');
    pre.setAttribute('data-nav',''); pre.tabIndex = 0; content.appendChild(pre); setFocus(pre);
  }
  function systems() {
    var content = modal('Systems', 'A LOOK BEHIND THE SCENES');
    if (!snapshot) { content.appendChild(text('p','Connect to Server to see service status.','empty-state')); return; }
    (snapshot.services || []).forEach(function (service) {
      var row = text('div','', 'detail-row');
      row.appendChild(text('strong',service.label));
      row.appendChild(text('span',!isFresh() || service.stale ? 'Status stale' : service.online ? 'Running' : service.state));
      row.appendChild(text('span','Uptime: ' + (isFresh() ? duration(service.uptime_seconds) : 'Unavailable')));
      content.appendChild(row);
    });
    content.appendChild(text('p','Server uptime: ' + (snapshot.host ? duration(snapshot.host.uptime_seconds) : 'Unavailable') + '. Status refreshes while Home is open.','detail-note'));
  }
  function setTheme(name,persist){
    if(name!=='winter'&&name!=='daily')name='midnight';
    document.body.dataset.theme=name;
    document.body.classList.toggle('daily',name==='daily');
    document.body.classList.toggle('winter',name==='winter');
    if(window.HALDaylight)window.HALDaylight.refresh(true);
    if(window.HALSnow)window.HALSnow.refresh();
    if(persist!==false)localStorage.setItem('hal-theme',name);
  }
  function themes(){
    var homeFocus=focusBeforeModal;
    var content=modal('Choose your view','THEMES');
    focusBeforeModal=homeFocus&&homeFocus.isConnected?homeFocus:$('settingsButton');
    var grid=text('div','','theme-grid');
    var choices=[['daily','Daily','A surprise every midnight, even offline.'],['winter','Snowfall','Falling snow with local dawn, daylight, dusk and night scenery.'],['midnight','Midnight','The original dark background and solid panels.']];
    choices.forEach(function(choice){
      var current=document.body.dataset.theme===choice[0];
      var option=button('','theme-option',function(){setTheme(choice[0]);closeModal();});
      option.setAttribute('aria-pressed',String(current));
      option.appendChild(text('span','','theme-preview '+choice[0]+'-preview'));
      option.appendChild(text('strong',choice[1]+(current?' · Selected':'')));
      option.appendChild(text('small',choice[2]));
      grid.appendChild(option);
    });
    content.appendChild(grid);setFocus(grid.querySelector('button'));
  }
  function settings() {
    var content = modal('Make it yours', 'HOME SETTINGS');
    var grid = text('div','', 'settings-grid');
    var choices = [
      ['TV settings','Picture, sound, inputs and network',function () { if (native) native.settings(); }],
      ['Home screen setup','Manage the launcher accessibility service',function () { if (native) native.accessibility(); }],
      ['Projectivy','Open your alternative home screen',function () { launch('com.spocky.projengmenu'); }],
      ['Refresh dashboard','Ask Server for the latest information',function () { if (native) native.refresh(); closeModal(); }],
      ['Theme','Choose Daily, Snowfall or Midnight',themes],
      ['Accent color','Switch between warm gold and muted rose',function () { document.body.classList.toggle('warm'); localStorage.setItem('hal-accent',document.body.classList.contains('warm')?'rose':'gold'); }],
      ['Ambient dimming','Dim Home after five minutes without input',function () { var enabled=localStorage.getItem('hal-dim')!=='off'; localStorage.setItem('hal-dim',enabled?'off':'on'); toast(enabled?'Ambient dimming off':'Ambient dimming on'); }],
      ['Falling snow','Turn the Snowfall theme animation on or off',function () {if(window.HALSnow)toast(window.HALSnow.toggle()?'Falling snow on':'Falling snow off');}]
    ];
    choices.forEach(function (choice) { var node=button('', 'setting-option',choice[2]); node.appendChild(text('strong',choice[0])); node.appendChild(text('small',choice[1])); grid.appendChild(node); });
    content.appendChild(grid); setFocus(grid.querySelector('button'));
  }
  function isFresh() { return Boolean(snapshot && live && !snapshot.feed_stale && typeof snapshot.collected_at === 'number' && Date.now()/1000 - snapshot.collected_at < 60 && Date.now()/1000 - snapshot.collected_at >= -5); }
  function renderReminders() {
    var target = $('reminderPreview'); target.replaceChildren();
    var data = snapshot && snapshot.reminders;
    if (!data || !data.available) { target.appendChild(text('p','Your reminders are unavailable.','empty-state')); $('reminderCount').textContent='—'; return; }
    $('reminderCount').textContent=data.unfinished+' open';
    var unfinished=(data.items || []).filter(function (item) {return !item.done;});
    unfinished.slice(0,config.maxReminderPreview).forEach(function (item) {
      var label=item.priority===null?item.text:item.text.replace(/^(?:\*\*)?(?:(?:priority|p)\s*)?\d+[.):\s-]+\s*/i,'');
      var row=text('div','', 'reminder-row'); row.appendChild(text('span',item.priority===null?'·':String(item.priority),'priority')); row.firstChild.dataset.level=String(item.priority); row.appendChild(text('span',label)); target.appendChild(row);
    });
    if (!unfinished.length) target.appendChild(text('p',data.raw.trim() && !(data.items || []).length ? 'Open your full list to see your reminders.' : 'All caught up. Your full list is one click away.','empty-state'));
  }
  function renderServices() {
    var fresh=isFresh(), host=fresh && snapshot.host || {};
    var hal=(snapshot && snapshot.services || []).find(item=>item.id==='hal-discord');
    var stale=!fresh||!hal||hal.stale, online=!stale&&hal.online&&snapshot.hal&&snapshot.hal.ready;
    var badge=$('halStatus'), target=$('servicePreview');
    badge.className='badge '+(stale?'stale':online?'online':'offline');
    badge.lastChild.textContent=stale?'HAL stale':!online?'HAL offline':
      (activityTimer?fastHal:snapshot.hal.activity?.state==='working')?'HAL active':'HAL ready';
    target.replaceChildren();
    function stat(label,value,unit){
      var row=text('div',label,'stat'), reading=text('b',value || '—');
      if(value&&unit)reading.appendChild(text('small',' '+unit));
      row.appendChild(reading);target.appendChild(row);
    }
    var disk=(host.storage||[]).find(d=>d.label==='Server system');
    stat('CPU',Number.isFinite(host.cpu_percent)?Math.round(host.cpu_percent)+'%':null);
    stat('RAM',Number.isFinite(host.ram_used_gib)?host.ram_used_gib.toFixed(1):null,
         '/ '+Math.round(host.ram_total_gib)+' GB');
    stat('Storage',Number.isFinite(disk?.free_bytes)?String(Math.round(disk.free_bytes/1073741824)):null,'GB free');
    function rate(n){return n>=10?String(Math.round(n)):n.toFixed(1);}
    stat('Network',Number.isFinite(host.down_mbps)&&Number.isFinite(host.up_mbps)?
         '↓ '+rate(host.down_mbps)+'  ↑ '+rate(host.up_mbps):null,'Mbps');
  }
  var portfolioCurrency=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
  function portfolioMoney(value, signed) {
    return (signed && value>0 ? '+' : '') + portfolioCurrency.format(value===0 ? 0 : value);
  }
  function portfolioStatus(data) {
    var age=Date.now()/1000-data.checked_at;
    if(data.stale_marks)return 'Stale prices';
    if(data.state==='complete')return 'Final value';
    if(!live)return 'Offline · saved';
    if(!isFresh() || age < -5 || age>data.max_age)return 'Update delayed';
    return data.state==='monitoring'?'Monitoring':'Running';
  }
  function portfolioData(){
    var p=snapshot && snapshot.portfolio;
    return p && p.available && p.start>0 && [p.start,p.equity,p.checked_at,p.realized,p.unrealized,
      p.trades,p.open,p.max_age].every(Number.isFinite) ? p : null;
  }
  function pendingCount(p){
    return Number.isInteger(p.pending) && p.pending>=0 ? String(p.pending) : '—';
  }
  function renderPortfolio(){
    var target=$('portfolioPreview'),p=portfolioData();
    target.replaceChildren();
    if(!p){
      target.appendChild(text('p',snapshot?'Paper portfolio unavailable':'Waiting for Server…','empty-state'));
      return;
    }
    var net=Math.round((p.equity-p.start)*100)/100, status=portfolioStatus(p);
    var value=text('strong',portfolioMoney(p.equity),'portfolio-value');
    if(value.textContent.length>10)value.classList.add('compact');
    target.appendChild(value);
    var change=portfolioMoney(net,true)+'  ('+(net>0?'+':'')+(net/p.start*100).toFixed(2)+'%)';
    target.appendChild(text('p',change,'portfolio-change '+(net>0?'gain':net<0?'loss':'')));
    var activity=text('div','','portfolio-activity');
    function count(label,total,kind){
      var item=text('p',label,kind);
      item.appendChild(text('strong',total));
      activity.appendChild(item);
    }
    count('Pending',pendingCount(p),'portfolio-pending');
    count('Executed',p.trades,'portfolio-executed');
    target.appendChild(activity);
    target.appendChild(text('p',status,'portfolio-state'+(['Monitoring','Running','Final value'].includes(status)?'':' warning')));
    target.appendChild(text('p',ago(p.checked_at),'portfolio-age'));
  }
  function portfolioDetails(){
    var content=modal('Paper portfolio','SIMULATION ONLY'),p=portfolioData();
    if(!p){content.appendChild(text('p','Portfolio data unavailable.','empty-state'));return;}
    function row(label,value,note){
      var item=text('div','','detail-row');
      item.appendChild(text('strong',label));
      item.appendChild(text('span',value));
      item.appendChild(text('span',note));
      content.appendChild(item);
    }
    row('Portfolio value',portfolioMoney(p.equity),portfolioStatus(p));
    row('Starting value',portfolioMoney(p.start),'Simulated USD');
    row('Net P&L',portfolioMoney(Math.round((p.equity-p.start)*100)/100,true),'Since start');
    row('Trade activity',pendingCount(p)+' pending',p.trades+' executed');
    row('Realized P&L',portfolioMoney(p.realized,true),(p.trades-p.open)+' closed');
    row('Unrealized P&L',portfolioMoney(p.unrealized,true),p.open+' open');
    content.appendChild(text('p','Last observation · '+ago(p.checked_at)+'. Open positions use the last available price.','detail-note'));
  }

  function headlineItems(){
    var data=snapshot&&snapshot.news,now=Date.now()/1000;
    return (data&&data.items||[]).filter(function(item){
      var title=String(item.title||'').normalize('NFKC');
      return title.trim()&&!/[?¿‽⁇⁈⁉]|\b(?:here[’']s what|what you need to know|everything you need to know|click (?:here|to)|read (?:on|more) to find out)\b/i.test(title)&&(!item.checked_at||now-item.checked_at<3600);
    }).map(function(item){
      var saved=!isFresh()||!data.checked_at||now-data.checked_at>=900||(data.unavailable_sources||[]).indexOf(item.source)>=0||typeof item.checked_at==='number'&&now-item.checked_at>=900;
      var deadline=typeof item.breaking_until==='number'?Math.min(item.breaking_until,item.published_at+86400):item.published_at+7200;
      var breaking=item.breaking===true&&typeof item.published_at==='number'&&now-item.published_at>=-300&&now<deadline;
      return {id:item.id,source:item.source,title:item.title,summary:item.summary||'',url:item.url,image:item.image,checked_at:item.checked_at||data.checked_at,published_at:item.published_at,breaking_priority:item.breaking_priority||2,breaking:breaking,saved:saved};
    });
  }
  function storyImage(row,item,lazy){
    if(typeof item.image!=='string'||item.image.length>8100||!/^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(item.image))return;
    var image=document.createElement('img');image.className='story-thumbnail';image.alt='';image.decoding='async';
    if(lazy)image.loading='lazy';
    image.onerror=function(){this.remove();};image.src=item.image;row.appendChild(image);
  }
  var pinnedRow=null, newsTrack=null, visibleHeadlines=[];
  function headlineRow(item){
    var row=text('div','','headline'+(item.breaking?' breaking-story':''));
    var main=text('div','','headline-main');
    var copy=text('div','','headline-copy');
    copy.appendChild(text('span',item.label,'headline-source'));
    copy.appendChild(text('h3',item.title));main.appendChild(copy);storyImage(main,item,false);row.appendChild(main);
    if(item.summary){
      var short=item.summary.match(/^.{40,115}?[.!?](?= |$)/);
      row.appendChild(text('p',short?short[0]:item.summary,'headline-summary'));
    }
    return row;
  }
  function sameHeadline(a,b){
    return a&&b&&a.id===b.id&&a.label===b.label&&a.title===b.title&&a.summary===b.summary&&a.image===b.image;
  }
  function scrollHeadlines(track,items){
    // The extra row starts below the clipped viewport. Drop the outgoing row
    // and clear the transform in one frame so the wrap has no visible jump.
    var outgoing=track.firstElementChild;
    outgoing.setAttribute('aria-hidden','true');
    track.appendChild(headlineRow(items[items.length-1]));
    var motion=track.animate([{transform:'translateY(0)'},{transform:'translateY(-'+(100/items.length)+'%)'}],
      {duration:650,easing:'cubic-bezier(.4,0,.2,1)',fill:'forwards'});
    motion.onfinish=function(){outgoing.remove();motion.cancel();};
  }
  function renderNews(){
    var target=$('newsPreview');
    var news=breakingReports();notifyBreaking(news);
    var ordinary=headlineItems().filter(function(item){return !item.breaking;}),rows=[];
    var featured=Date.now()<breakingUntil&&news.items.find(function(item){return breakingKey(item)===breakingFocus;});
    featured=featured||news.items[Math.floor(Date.now()/1000/12)%Math.max(1,news.items.length)];
    var count=Math.min(config.maxNewsPreview-(featured?1:0),ordinary.length);
    for(var index=0;index<count;index++){
      var item=ordinary[(newsIndex+index)%ordinary.length];
      item.label=item.source+(item.saved?' · cached':item.published_at?' · '+ago(item.published_at):'');
      rows.push(item);
    }
    if(!featured&&!count){
      target.replaceChildren(text('p',snapshot?'Headlines are temporarily unavailable.':'Fetching your headlines…','empty-state'));
      pinnedRow=null;newsTrack=null;visibleHeadlines=[];
      return;
    }
    if(!pinnedRow&&!newsTrack)target.replaceChildren();
    target.style.setProperty('--headline-count',count+(featured?1:0));
    if(featured)featured.label=(featured.saved?'SAVED · ':'BREAKING · ')+featured.source+' · '+ago(featured.published_at);
    var slotChanged=Boolean(featured)!==Boolean(pinnedRow);
    if(!sameHeadline(featured,pinnedRow)){
      if(pinnedRow)target.firstElementChild.remove();
      if(featured)target.prepend(headlineRow(featured));
      pinnedRow=featured;
    }
    // Clock ticks, breaking-story changes and identical feed polls leave an
    // in-flight scroll alone. Only animate a genuine one-row advance.
    var sameSize=count===visibleHeadlines.length;
    if(sameSize&&rows.every(function(row,i){return sameHeadline(row,visibleHeadlines[i]);}))return;
    var advance=!slotChanged&&sameSize&&count>1&&newsTrack&&newsTrack.childElementCount===count&&
      rows.slice(0,-1).every(function(row,i){return sameHeadline(row,visibleHeadlines[i+1]);});
    visibleHeadlines=rows;
    if(advance&&dashboardVisible&&!document.hidden&&newsTrack.animate&&!window.matchMedia('(prefers-reduced-motion: reduce)').matches){
      scrollHeadlines(newsTrack,rows);
      return;
    }
    if(newsTrack)newsTrack.parentElement.remove();
    newsTrack=null;
    if(!count)return;
    var viewport=text('div','','news-window');
    viewport.style.setProperty('--regular-count',count);
    newsTrack=text('div','','news-track');
    rows.forEach(function(item){newsTrack.appendChild(headlineRow(item));});
    viewport.appendChild(newsTrack);target.appendChild(viewport);
  }
  function moreNews(){
    var content=modal('Headlines','US · POLITICS · BUSINESS · SCIENCE · HEALTH · SPORT · CULTURE · TECH');
    var items=breakingReports().all.concat(headlineItems().filter(function(item){return !item.breaking;}));
    if(!items.length){content.appendChild(text('p','Headlines are temporarily unavailable.','empty-state'));return;}
    var list=text('div','','reminder-file');list.setAttribute('data-nav','');list.tabIndex=0;
    items.forEach(function(item){var row=text('div','','news-list-item'+(item.breaking?' breaking-story':'')),copy=text('div','','headline-copy');copy.appendChild(text('small',(item.breaking?(item.saved?'SAVED · ':'BREAKING · '):'')+item.source+(item.saved?' · cached':'')));copy.appendChild(text('div',item.title));if(item.summary)copy.appendChild(text('p',item.summary,'headline-summary'));row.appendChild(copy);storyImage(row,item,true);list.appendChild(row);});
    content.appendChild(list);setFocus(list);
  }
  function clockAt(seconds){return clockFormat.format(new Date(seconds*1000));}
  function ago(seconds){var elapsed=Math.max(0,Date.now()/1000-seconds);return elapsed<60?'just now':duration(elapsed)+' ago';}
  function countdown(seconds){seconds=Math.max(0,Math.ceil(seconds));return seconds<60?seconds+'s':duration(Math.ceil(seconds/60)*60);}
  function todayKey(){var p=new Intl.DateTimeFormat('en-US',{timeZone:config.timezone,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()),values={};p.forEach(function(x){values[x.type]=x.value;});return values.year+'-'+values.month+'-'+values.day;}
  function workAge(){var work=snapshot&&snapshot.work;return work&&typeof work.checked_at==='number'?Date.now()/1000-work.checked_at:Infinity;}
  function workSaved(){var work=snapshot&&snapshot.work;return Boolean(work&&work.available&&Array.isArray(work.days)&&workAge()>=-5&&workAge()<86400);}
  function workFresh(){return Boolean(workSaved()&&isFresh()&&!snapshot.work.refresh_failed&&workAge()<600);}
  function workSavedNote(){return (live?'Calendar update delayed':'Offline')+' · saved '+ago(snapshot.work.checked_at);}
  function timeline(day){
    var wrapper=text('div','','work-timeline'),result=text('div','','timeline'),hours=text('div','','timeline-hours'),span=day.end-day.start;
    wrapper.appendChild(result);
    if(!(span>0))return wrapper;
    (day.busy||[]).forEach(function(interval){var block=text('span','','busy-block');block.style.left=(interval.start-day.start)/span*100+'%';block.style.width=(interval.end-interval.start)/span*100+'%';result.appendChild(block);});
    var first=Math.ceil(day.start/60)*60,parts=clockFormat.formatToParts(new Date(first*1000));
    var minute=Number(parts.find(function(part){return part.type==='minute';}).value);
    first+=(60-minute)%60*60;
    for(var hour=first;hour<=day.end;hour+=3600){
      var position=(hour-day.start)/span*100,tick=text('span','','timeline-tick');
      tick.style.left=position+'%';tick.setAttribute('aria-hidden','true');result.appendChild(tick);
      if(position>3&&position<97){
        var label=text('span',clockFormat.formatToParts(new Date(hour*1000)).find(function(part){return part.type==='hour';}).value,'timeline-hour');
        label.style.left=position+'%';label.title=clockAt(hour);hours.appendChild(label);
      }
    }
    var now=Date.now()/1000;if(now>=day.start&&now<day.end){var mark=text('span','','now-marker');mark.style.left=(now-day.start)/span*100+'%';result.appendChild(mark);}
    wrapper.appendChild(hours);
    var labels=text('div','','timeline-labels');labels.appendChild(text('span',clockAt(day.start)));labels.appendChild(text('span',clockAt(day.end)));wrapper.appendChild(labels);
    return wrapper;
  }
  function renderWork(){
    var target=$('workPreview');target.replaceChildren();
    if(!workSaved()){target.appendChild(text('p','Work availability is unavailable or out of date.','empty-state'));return;}
    var day=(snapshot.work.days||[]).find(function(item){return item.date===todayKey();});
    if(!day){target.appendChild(text('p','Today’s availability is unavailable.','empty-state'));return;}
    if(!workFresh()){
      target.appendChild(text('p','Saved schedule','work-status saved'));
      target.appendChild(text('p',workSavedNote(),'work-saved-note'));
      if(day.working)target.appendChild(timeline(day));
      else target.appendChild(text('p','No work scheduled in the saved calendar.','empty-state'));
      return;
    }
    if(!day.working){target.appendChild(text('p','No work scheduled today','work-status'));appendNextWork(target);return;}
    var now=Date.now()/1000,busy=(day.busy||[]).find(function(item){return item.start<=now&&item.end>now;}),next=(day.busy||[]).find(function(item){return item.start>now;});
    var inside=now>=day.start&&now<day.end;
    target.appendChild(text('p',inside?(busy?'Busy now':'Free now'):'Outside work hours','work-status'+(busy?' busy':'')));
    if(inside)target.appendChild(text('p',(busy?'Free in ':next?'Busy in ':'Work ends in ')+countdown((busy?busy.end:next?next.start:day.end)-now),'work-countdown'));
    else appendNextWork(target);
    target.appendChild(timeline(day));
  }
  function appendNextWork(target){
    var now=Date.now()/1000,next=(snapshot.work.days||[]).find(function(day){return day.working&&day.start>now;});
    target.appendChild(text('p',next?'Work starts in '+countdown(next.start-now):'No upcoming work in this calendar window','work-countdown'));
  }

  function weatherLabel(code){
    if(code===0)return 'Clear skies';if(code<=2)return 'Partly cloudy';if(code===3)return 'Overcast';
    if(code===45||code===48)return 'Foggy';if(code>=51&&code<=57)return 'Drizzle';
    if(code>=61&&code<=67)return 'Rain';if(code>=71&&code<=77)return 'Snow';
    if(code>=80&&code<=82)return 'Rain showers';if(code===85||code===86)return 'Snow showers';
    if(code>=95)return 'Thunderstorms';return 'Conditions unavailable';
  }
  function weatherFresh(){var data=snapshot&&snapshot.weather,now=Date.now()/1000;return Boolean(data&&data.available&&live&&now-data.checked_at<1800&&now-data.checked_at>=-5&&now-data.observed_at<3600);}
  function degrees(value){return typeof value==='number'?Math.round(value)+'°':'—';}
  function renderWeather(){
    var data=snapshot&&snapshot.weather,available=data&&data.available;
    $('weatherTemp').textContent=available?degrees(data.temperature)+'F':'—°F';
    var label=available?weatherLabel(data.code):'Weather unavailable';
    $('weatherButton').setAttribute('aria-label',label+' · Local weather details');
    $('weatherCondition').textContent=!available?'Unavailable':weatherFresh()?'':'Saved';
    var sun='M24 16a8 8 0 1 1-16 0a8 8 0 1 1 16 0M16 1v3M16 28v3M1 16h3M28 16h3M5.5 5.5l2 2M24.5 24.5l2 2M5.5 26.5l2-2M24.5 7.5l2-2';
    var cloud='M8 22a6 6 0 0 1-1-12 9 9 0 0 1 17 1 5.5 5.5 0 1 1 0 11Z';
    var code=available?data.code:null;
    $('weatherSymbol').setAttribute('d',!available?'':code===0?(data.is_day===0?'M14 3A13 13 0 1 0 29 18A12 12 0 0 1 14 3Z':sun):
      cloud+(code>=95?'M17 17l-5 8h6l-4 6':code>=51?'M10 25l-2 4M17 25l-2 4M24 25l-2 4':code<3?'M25 2v3M30 6l-2 2M19 3l1 2':''));

  }
  function weatherDetails(){
    var content=modal('Local weather','LOCAL WEATHER · FAHRENHEIT'),data=snapshot&&snapshot.weather;
    if(!data||!data.available){content.appendChild(text('p','Local weather is temporarily unavailable.','empty-state'));return;}
    content.appendChild(text('p',degrees(data.temperature)+'F · '+weatherLabel(data.code),'work-status'));
    content.appendChild(text('p','Feels like '+degrees(data.feels_like)+'F · Wind '+Math.round(data.wind_mph)+' mph','detail-note'));
    content.appendChild(text('p','Today: high '+degrees(data.high)+'F / low '+degrees(data.low)+'F · Precipitation chance '+data.rain_chance+'%','detail-note'));
    content.appendChild(text('p',(weatherFresh()?'Updated ':'Saved forecast · updated ')+ago(data.checked_at)+'. Forecast data, not severe weather warnings.','detail-note'));
    content.appendChild(text('p','Weather data by Open-Meteo · open-meteo.com · CC BY 4.0','detail-note'));
  }
  function breakingReports(){
    var items=headlineItems().filter(function(item){return item.breaking;});
    items.sort(function(a,b){return Number(a.saved)-Number(b.saved)||(b.published_at-a.published_at)||(b.breaking_priority-a.breaking_priority);});
    return {items:items.slice(0,3),all:items,fresh:isFresh(),failed:[]};
  }
  function breakingKey(item){return item.id?'id:'+item.id:JSON.stringify([item.source,item.url,item.title]);}
  function breakingSaved(news,item){return Boolean(item.saved||!news.fresh||news.failed.indexOf(item.source)>=0||Date.now()/1000-item.checked_at>=900);}
  function notifyBreaking(news){
    var now=Date.now();
    if(!dashboardVisible||document.hidden||!isFresh()||!news.fresh||now-lastBreakingFlash<12000)return;
    var unseen=news.items.filter(function(item){return !breakingSaved(news,item)&&breakingSeen.indexOf(breakingKey(item))<0;});
    if(!unseen.length)return;
    unseen.forEach(function(item){breakingSeen.push(breakingKey(item));});
    breakingSeen=breakingSeen.slice(-128);
    try {localStorage.setItem('hal-breaking-seen',JSON.stringify(breakingSeen));} catch(error) {}
    breakingFocus=breakingKey(unseen[0]);breakingUntil=now+12000;lastBreakingFlash=now;
    // One silent pulse per batch; polling and incident status updates do not repeat it.
    var flash=$('breakingFlash');flash.classList.remove('pulse');void flash.offsetWidth;flash.classList.add('pulse');
  }
  function workWeek(){
    var content=modal('Your work week','ANONYMOUS AVAILABILITY');
    if(!workSaved()){content.appendChild(text('p','Work availability is unavailable or out of date.','empty-state'));return;}
    if(!workFresh())content.appendChild(text('p',workSavedNote()+'. Availability may have changed.','detail-note'));
    content.appendChild(text('p','Chicago time · green is free, rose is busy. Outlook publishing may lag.','detail-note'));
    var list=text('div','','reminder-file');list.setAttribute('data-nav','');list.tabIndex=0;
    (snapshot.work.days||[]).forEach(function(day){var row=text('div','','work-day'),heading=text('div','','work-day-heading');heading.appendChild(text('strong',new Intl.DateTimeFormat('en-US',{timeZone:config.timezone,weekday:'long',month:'short',day:'numeric'}).format(new Date(day.start*1000))));heading.appendChild(text('span',day.working?clockAt(day.start)+' – '+clockAt(day.end):'No work scheduled'));row.appendChild(heading);if(day.working)row.appendChild(timeline(day));list.appendChild(row);});
    content.appendChild(list);setFocus(list);
  }
  var resetDate=new Intl.DateTimeFormat('en-US',{timeZone:config.timezone,weekday:'short',month:'short',day:'numeric'});
  function renderCodex(){
    renderCodexWindow(10080,'codexPreview','usageFreshness',resetDate);
  }
  function renderCodexWindow(minutes,targetId,freshnessId,resetFormat){
    var target=$(targetId),codex=snapshot&&snapshot.codex;
    target.replaceChildren();
    var week=codex&&codex.available&&Array.isArray(codex.windows)&&codex.windows.find(w=>w.window_minutes===minutes);
    if(!week||!Number.isFinite(week.used_percent)||week.used_percent<0||week.used_percent>100){
      $(freshnessId).textContent=''; target.textContent='Unavailable';return;
    }
    var age=Date.now()/1000-codex.checked_at;
    var pending=week.resets_at&&week.resets_at<=Date.now()/1000;
    var stale=!isFresh()||!Number.isFinite(age)||age>900||age < -5||pending;
    $(freshnessId).textContent=stale?'Last observed':'Updated '+ago(codex.checked_at);
    var remaining=100-week.used_percent;
    target.appendChild(text('span',Math.round(remaining)+'% left'));
    if(week.resets_at)target.appendChild(text('span',pending?'Reset pending refresh':'Resets '+resetFormat.format(week.resets_at*1000),'usage-reset'));
    var bar=text('div','','usage-bar'),fill=text('div','','usage-fill');
    fill.style.width=remaining+'%';
    bar.appendChild(fill);target.appendChild(bar);
  }
  function renderFreshness() {
    var fresh=isFresh(), badge=$('linkBadge');
    badge.className='badge '+(fresh?'online':snapshot?'stale':'offline');
    badge.querySelector('span').textContent=fresh?'Server online':snapshot?'Server saved':'Server offline';
    var age=snapshot && snapshot.collected_at ? Math.max(0,Math.floor(Date.now()/1000-snapshot.collected_at)) : null;
    $('freshness').textContent=age===null?'Local home is ready':fresh?'Updated '+(age<5?'just now':age+'s ago'):'Last update '+(age<60?age+'s':duration(age))+' ago';
  }
  window.receiveApps=function (value) {
    try { apps=JSON.parse(value); } catch (error) {return;}
    $('appCount').textContent=apps.length+' apps on your TV';
  };
  // Keep foreground activity independent of the slower cached dashboard.
  var activityTimer=0, fastHal=false;
  function fallbackActivity(){
    var running=isFresh()&&snapshot.hal?.activity?.state==='working'?['HAL']:[];
    window.HomeNetwork.receive(isFresh()?snapshot.signals:null,running,8);
  }
  window.receiveActivity=function(value){
    clearTimeout(activityTimer);
    activityTimer=0;
    var state=value&&JSON.parse(value);
    if(!state||!Array.isArray(state.running)||!Array.isArray(state.signals)){
      fallbackActivity();renderServices();return;
    }
    var wasActive=activityTimer&&fastHal;
    fastHal=state.running.includes('HAL');
    activityTimer=setTimeout(function(){activityTimer=0;fallbackActivity();renderServices();},8000);
    if(wasActive!==fastHal)renderServices();
    window.HomeNetwork.receive(state.signals,state.running,5);
  };
  window.receiveSnapshot=function (value,connected) {
    try {snapshot=JSON.parse(value);} catch (error) {return;}
    live=connected; receivedAt=Date.now();
    if(!activityTimer)fallbackActivity();
    renderReminders();renderServices();renderNews();renderFreshness();renderWork();renderCodex();renderWeather();renderPortfolio();
  };
  window.receiveNetworkError=function () {live=false;if(!activityTimer)window.HomeNetwork.receive(null);renderFreshness();renderServices();renderNews();renderWork();renderCodex();renderWeather();renderPortfolio();};

  var previousVisibility=window.halVisibility;
  window.halVisibility=function(visible){
    dashboardVisible=visible!==false;
    if(!dashboardVisible)$('breakingFlash').classList.remove('pulse');
    if(!dashboardVisible){clearTimeout(activityTimer);activityTimer=0;}
    window.HomeNetwork.visible(dashboardVisible);
    if(previousVisibility)previousVisibility(visible);
  };
  $('breakingFlash').addEventListener('animationend',function(){this.classList.remove('pulse');});

  window.halKey=function (key) {
    interaction();
    if (key==='menu') { settings(); return; }
    if (key==='back') { if(!overlay.hidden)closeModal(); else setFocus($('firstApp')); return; }
    var active=document.activeElement;
    if(key==='ok') { if(active && active.tagName==='BUTTON')active.click(); return; }
    if(active && active.classList.contains('reminder-file') && (key==='down'||key==='up')) {active.scrollTop+=(key==='down'?1:-1)*100;return;}
    var scope=overlay.hidden?$('home'):overlay;
    var nodes=Array.prototype.filter.call(scope.querySelectorAll('[data-nav]'),function(node){return node.getClientRects().length && !node.disabled;});
    if(!nodes.length)return;
    if(nodes.indexOf(active)===-1){setFocus(nodes[0]);return;}
    if(overlay.hidden){
      var appsRow=Array.from(document.querySelectorAll('.app-tile'));
      var appIndex=appsRow.indexOf(active);
      var panels=[$('remindersButton'),$('workButton'),$('servicesButton'),$('portfolioButton')];
      var panelIndex=panels.indexOf(active);
      if(appIndex>=0){
        if(key==='up')setFocus(panels[appIndex]);
        if(key==='left'&&appIndex>0)setFocus(appsRow[appIndex-1]);
        if(key==='right')setFocus(appsRow[appIndex+1]||$('newsButton'));
        return;
      }
      if(panelIndex>=0){
        if(key==='down')setFocus(appsRow[panelIndex]);
        if(key==='up')setFocus($('weatherButton'));
        if(key==='right')setFocus(panels[panelIndex+1]||$('newsButton'));
        if(key==='left'&&panelIndex>0)setFocus(panels[panelIndex-1]);
        return;
      }
      var topRow=[$('weatherButton'),$('newsButton'),$('settingsButton')], i=topRow.indexOf(active);
      if(i>=0){
        if(key==='left')setFocus(i===1?panels[3]:topRow[i-1]);
        if(key==='right')setFocus(topRow[i+1]);
        if(key==='down')setFocus(i===0?panels[0]:i===1?appsRow[3]:topRow[1]);
        return;
      }
    }
    // Left panel titles navigate as whole cards, independent of label width.
    function bounds(node){
      var panel=node.closest('.panels .panel');
      return (panel||node).getBoundingClientRect();
    }
    var current=bounds(active),cx=current.left+current.width/2,cy=current.top+current.height/2;
    var horizontal=key==='left'||key==='right',positive=key==='right'||key==='down';
    var best=null,bestScore=Infinity;
    nodes.forEach(function(node){
      if(node===active)return;
      var rect=bounds(node),dx=rect.left+rect.width/2-cx,dy=rect.top+rect.height/2-cy;
      var axis=horizontal?dx:dy,cross=horizontal?dy:dx;
      if((positive?axis:-axis)<2)return;
      var overlap=horizontal?Math.min(current.bottom,rect.bottom)>Math.max(current.top,rect.top):Math.min(current.right,rect.right)>Math.max(current.left,rect.left);
      var score=Math.abs(axis)+Math.abs(cross)*(overlap?.25:3)+(overlap?0:50);
      if(score<bestScore){bestScore=score;best=node;}
    });
    setFocus(best);
  };

  function tick() {
    var now=new Date(),parts=clockFormat.formatToParts(now),time='',period='';
    if(window.HALDaylight)window.HALDaylight.refresh(false,now);
    parts.forEach(function(part){if(part.type==='dayPeriod')period=part.value;else if(part.type!=='literal'||part.value.indexOf(':')>=0)time+=part.value;});
    $('clockTime').textContent=time.trim();$('clockPeriod').textContent=period;
    $('date').textContent=dateFormat.format(now);
    renderFreshness();
    renderWork();renderWeather();renderNews();renderPortfolio();
    if(snapshot && !isFresh()){renderServices();renderCodex();}
    if(snapshot && now.getSeconds()===0){renderWork();renderCodex();}
    if(Date.now()-lastInput>15000&&overlay.hidden&&document.activeElement===$('firstApp'))document.body.classList.remove('interacting');
    var ambient=localStorage.getItem('hal-dim')!=='off' && Date.now()-lastInput>config.ambientAfterSeconds*1000;
    document.body.classList.toggle('ambient',ambient);
    $('home').style.transform=ambient?'translate('+((now.getMinutes()%3)-1)*2+'px,'+((now.getMinutes()%5)-2)+'px)':'';
  }
  $('settingsButton').onclick=settings;$('allAppsButton').onclick=allApps;$('remindersButton').onclick=reminders;$('servicesButton').onclick=systems;$('closeOverlay').onclick=closeModal;
  $('newsButton').onclick=moreNews;$('workButton').onclick=workWeek;
  $('weatherButton').onclick=weatherDetails;
  $('portfolioButton').onclick=portfolioDetails;
  Array.prototype.forEach.call(document.querySelectorAll('[data-package]'),function(node){node.onclick=function(){launch(node.getAttribute('data-package'));};});
  document.addEventListener('keydown',function(event){var keys={ArrowLeft:'left',ArrowRight:'right',ArrowUp:'up',ArrowDown:'down',Enter:'ok',Escape:'back'};if(keys[event.key]){event.preventDefault();window.halKey(keys[event.key]);}});
  document.addEventListener('pointerdown',interaction);
  // Opt existing installs into Daily once, then honour every manual choice.
  if(!localStorage.getItem('hal-daily-v1'))setTheme(config.defaultTheme);
  else setTheme(localStorage.getItem('hal-theme')||config.defaultTheme,false);
  if(localStorage.getItem('hal-accent')==='rose')document.body.classList.add('warm');
  tick();setInterval(tick,1000);setInterval(function(){newsIndex++;renderNews();},config.newsRotationSeconds*1000);
  setFocus($('firstApp'));
  if(native)native.ready();
}());
