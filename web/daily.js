/* One offline wallpaper per local calendar day. SCENES.md lists the sources. */
(function () {
  'use strict';
  var categories=6, perCategory=7, count=categories*perCategory;
  var key='hal-daily-v1', selection=null;
  try { selection=JSON.parse(localStorage.getItem(key)); } catch(ignore) {}
  if(!selection || !Array.isArray(selection.order) || selection.order.length!==count ||
     new Set(selection.order).size!==count ||
     !selection.order.every(function(n){return Number.isInteger(n)&&n>=0&&n<count;}) ||
     !Number.isInteger(selection.index) || selection.index<0 || selection.index>=count)selection=null;

  function shuffle(items){
    for(var i=items.length-1;i>0;i--){
      var j=Math.floor(Math.random()*(i+1)),tmp=items[j];
      items[j]=items[i];items[i]=tmp;
    }
    return items;
  }
  function category(id){return Math.floor(id/perCategory);}
  function newOrder(previous){
    // Each six-day round visits every category. Defer the most recent
    // three rounds until the second half of the next cycle.
    var pool=previous||Array.from({length:count},function(_,i){return i;});
    var groups=Array.from({length:categories},function(_,group){
      var ids=pool.filter(function(id){return category(id)===group;});
      return previous?shuffle(ids.slice(0,4)).concat(shuffle(ids.slice(4))):shuffle(ids);
    });
    var order=[],last=previous?category(previous[count-1]):-1;
    for(var i=0;i<perCategory;i++){
      var round=shuffle(groups.map(function(ids){return ids[i];}));
      if(category(round[0])===last)round.push(round.shift());
      order=order.concat(round);
      last=category(round[categories-1]);
    }
    return order;
  }
  window.refreshDailyScene=function(day){
    if(!document.body.dataset.theme)return; // The solar clock runs once before theme migration.
    if(!selection||selection.day!==day){
      if(!selection||selection.index===count-1){
        selection={order:newOrder(selection&&selection.order),index:0};
      }else selection.index++;
      selection.day=day;
      try {localStorage.setItem(key,JSON.stringify(selection));} catch(ignore) {}
    }
    var id=String(selection.order[selection.index]);
    if(document.body.dataset.scene===id)return;
    document.body.dataset.scene=id;
    document.body.style.setProperty('--daily-scene','url("assets/daily/'+id+'.webp")');
  };
}());
