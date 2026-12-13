/* Percorso: assets/notch/js/icons.js — set di icone SVG inline (viewBox 24). */
(function(N){'use strict';
const F='fill="currentColor" stroke="none"';
N.ICONS={
 mic:'<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 19v3"/>',
 dash:'<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="3" width="8" height="5" rx="1"/><rect x="13" y="12" width="8" height="9" rx="1"/><rect x="3" y="15" width="8" height="6" rx="1"/>',
 moon:'<path d="M20 14.7A8.7 8.7 0 1 1 9.3 4a7 7 0 0 0 10.7 10.7Z"/>',
 pin:'<path d="M12 17v5M8 3h8l-1.5 6.5L18 13H6l3.5-3.5L8 3Z"/>',
 trash:'<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/>',
 up:'<path d="M6 15l6-6 6 6"/>',
 x:'<path d="M6 6l12 12M18 6 6 18"/>',
 power:'<path d="M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0"/>',
 send:'<path d="M22 2 11 13M22 2l-7 20-4-9-9-4 20-7Z"/>',
 app:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
 closeapp:'<circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/>',
 sys:'<rect x="6" y="6" width="12" height="12" rx="1"/><rect x="9.5" y="9.5" width="5" height="5"/><path d="M12 1v3M12 20v3M1 12h3M20 12h3"/>',
 vol:'<path d="M11 5 6 9H3v6h3l5 4V5Z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>',
 sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M2 12h2M20 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4"/>',
 web:'<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35"/>',
 url:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
 history:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
 suggest:'<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3Z"/>',
 screen:'<rect x="3" y="4" width="18" height="12" rx="1"/><path d="M8 20h8M12 16v4"/>',
 mail:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
 home:'<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
 music:'<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
 tray:'<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.55-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
 bot:'<rect x="5" y="8" width="14" height="11" rx="2"/><circle cx="9.5" cy="13.5" r="1.3" '+F+'/><circle cx="14.5" cy="13.5" r="1.3" '+F+'/><path d="M12 8V5"/><circle cx="12" cy="4" r="1" '+F+'/>',
 pulse:'<polyline points="3 12 7 12 9 6 13 18 15 12 21 12"/>',
 flask:'<path d="M9 3h6M10 3v6L4.5 19a1.5 1.5 0 0 0 1.3 2.2h12.4a1.5 1.5 0 0 0 1.3-2.2L14 9V3"/>',
 play:'<polygon points="7 4 20 12 7 20 7 4" '+F+'/>',
 pause:'<rect x="6" y="4" width="4" height="16" rx="1" '+F+'/><rect x="14" y="4" width="4" height="16" rx="1" '+F+'/>',
 next:'<polygon points="5 4 15 12 5 20 5 4" '+F+'/><line x1="19" y1="5" x2="19" y2="19"/>',
 prev:'<polygon points="19 20 9 12 19 4 19 20" '+F+'/><line x1="5" y1="19" x2="5" y2="5"/>',
 file:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/>',
 image:'<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/>',
 archive:'<path d="M21 8v13H3V8"/><path d="M1 3h22v5H1z"/><path d="M10 12h4"/>',
 code:'<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>',
 wifi:'<path d="M2 8.5a16 16 0 0 1 20 0"/><path d="M5 12.5a11 11 0 0 1 14 0"/><path d="M8.5 16.5a6 6 0 0 1 7 0"/><circle cx="12" cy="20" r="1" '+F+'/>',
 battery:'<rect x="1" y="6" width="18" height="12" rx="2"/><rect x="19" y="9" width="3" height="6" rx="1" '+F+'/>',
 check:'<polyline points="20 6 9 17 4 12"/>',
 share:'<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.6 13.5l6.8 4M15.4 6.5l-6.8 4"/>',
 spark:'<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3z"/>'
};
N.icon=function(name){
  const s=document.createElementNS('http://www.w3.org/2000/svg','svg');
  s.setAttribute('viewBox','0 0 24 24');s.setAttribute('class','ic');s.innerHTML=N.ICONS[name]||'';return s;
};
})(window.AykoNotch);
