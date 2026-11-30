/* =============================================================================
   localizacao.js — TRANSCEND WebGIS
   Ubicación del aparato (GPS del celular o ubicación del navegador):
   - botón «Mi ubicación» en el mapa: muestra la posición y el círculo de
     precisión, y la sigue mientras está encendido;
   - APP.gps.seguir(fn): lo usa validacao.js para marcar un punto donde está
     el usuario (con el mismo cuestionario).
   El GPS no necesita internet, pero el navegador solo da la ubicación en https
   (sitio publicado) o en localhost, y siempre pide permiso al usuario.
   ========================================================================== */
(function () {
  'use strict';

  const APP = window.TRANSCEND_APP;
  const map = APP.map;
  const T = () => APP.T().val;
  const temGps = 'geolocation' in navigator;
  const disponivel = temGps && window.isSecureContext;
  const ZOOM = 16;

  // Posición: debajo de las validaciones (no tapa los clics sobre ellas)
  map.createPane('gps');
  const pane = map.getPane('gps');
  pane.style.zIndex = 440; pane.style.pointerEvents = 'none';
  const rend = L.svg({ pane: 'gps' });
  const AZUL = '#1a73e8';
  const circulo = L.circle([0, 0], { pane: 'gps', renderer: rend, interactive: false, radius: 1,
    color: AZUL, weight: 1, opacity: 0.6, fillColor: AZUL, fillOpacity: 0.12 });
  const ponto = L.circleMarker([0, 0], { pane: 'gps', renderer: rend, interactive: false, radius: 7,
    color: '#fff', weight: 2.5, fillColor: AZUL, fillOpacity: 1 });

  let watchId = null, ultima = null, centrar = false;
  const ouvintes = new Set();

  // code 0: el navegador no da ubicación aquí (sin soporte o sin https)
  function erroTexto(e) {
    const t = T();
    if (!e || e.code === 0) return temGps ? t.gpsInsecure : t.gpsUnsupported;
    return e.code === 1 ? t.gpsDenied : e.code === 3 ? t.gpsTimeout : t.gpsUnavailable;
  }
  const irPara = (p) => map.setView([p.lat, p.lon], Math.max(map.getZoom(), ZOOM));

  function iniciar() {
    if (watchId != null) return;
    watchId = navigator.geolocation.watchPosition((pos) => {
      const c = pos.coords;
      ultima = { lat: c.latitude, lon: c.longitude, acc: Math.max(1, Math.round(c.accuracy)), em: pos.timestamp };
      circulo.setLatLng([ultima.lat, ultima.lon]).setRadius(ultima.acc);
      ponto.setLatLng([ultima.lat, ultima.lon]);
      if (!map.hasLayer(ponto)) { circulo.addTo(map); ponto.addTo(map); }
      if (centrar) { centrar = false; irPara(ultima); }
      ouvintes.forEach((f) => f(ultima, null));
      ctrl.estado();
    }, (e) => {
      ouvintes.forEach((f) => f(ultima, e));
      // sin permiso no hay nada más que esperar; en los otros errores el navegador sigue intentando
      if (e.code === 1) parar();
    }, { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 });
  }
  function parar() {
    if (watchId != null) navigator.geolocation.clearWatch(watchId);
    watchId = null; ultima = null; centrar = false;
    circulo.remove(); ponto.remove();
  }
  const pararSeOcioso = () => { if (!ouvintes.size) parar(); };

  // fn(posición, error) en cada lectura; devuelve la función para dejar de seguir.
  // El mapa se centra en la primera lectura.
  function seguir(fn) {
    if (!disponivel) { setTimeout(() => fn(null, { code: 0 }), 0); return () => {}; }
    ouvintes.add(fn);
    if (ultima) { irPara(ultima); fn(ultima, null); } else centrar = true;
    iniciar();
    return () => { ouvintes.delete(fn); pararSeOcioso(); ctrl.estado(); };
  }

  // ------------------------------------------------------------------ botón «Mi ubicación»
  let pararBotao = null;
  function desligar() {
    const f = pararBotao; pararBotao = null;
    if (f) f();
    ctrl.estado();
  }
  function alternar() {
    if (pararBotao) {
      // encendido: si la posición salió de la pantalla, vuelve a ella; si no, apaga
      if (ultima && !map.getBounds().contains([ultima.lat, ultima.lon])) { irPara(ultima); return; }
      desligar(); return;
    }
    pararBotao = seguir((p, e) => {
      if (e && (e.code === 0 || e.code === 1)) { alert(erroTexto(e)); desligar(); }
    });
    ctrl.estado();
  }

  const ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="6.5"/><circle cx="12" cy="12" r="2" fill="currentColor"/><path d="M12 2v3.5M12 18.5V22M2 12h3.5M18.5 12H22" stroke-linecap="round"/></svg>';
  const CtrlGps = L.Control.extend({
    options: { position: 'topright' },
    onAdd() {
      const d = L.DomUtil.create('div', 'leaflet-bar ctrl-gps');
      d.innerHTML = `<a href="#" role="button" aria-pressed="false">${ICON}</a>`;
      this._a = d.querySelector('a');
      L.DomEvent.on(this._a, 'click', (e) => { L.DomEvent.preventDefault(e); alternar(); });
      L.DomEvent.disableClickPropagation(d);
      return d;
    },
    titulos() { const s = T().ctrlLocate; this._a.title = s; this._a.setAttribute('aria-label', s); },
    estado() {
      if (!this._a) return;
      const on = !!pararBotao;
      this._a.classList.toggle('is-on', on);
      this._a.classList.toggle('is-buscando', watchId != null && !ultima);
      this._a.setAttribute('aria-pressed', String(on));
    },
  });
  const ctrl = new CtrlGps().addTo(map);
  ctrl.titulos();
  document.addEventListener('transcend:lang', () => ctrl.titulos());

  APP.gps = { disponivel, seguir, erro: erroTexto };
}());
