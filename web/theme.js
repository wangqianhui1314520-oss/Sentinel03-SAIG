(function () {
  'use strict';
  var KEY = 'saig03-theme';
  var root = document.documentElement;
  var media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  function stored() {
    try { var v = localStorage.getItem(KEY); return v === 'light' || v === 'dark' ? v : null; } catch (e) { return null; }
  }
  function label(mode) {
    var b = document.getElementById('theme');
    if (!b) return;
    b.textContent = mode === 'dark' ? '浅色' : '深色';
    b.setAttribute('aria-label', mode === 'dark' ? '切换到浅色主题' : '切换到深色主题');
    b.title = mode === 'dark' ? '切换到浅色主题' : '切换到深色主题';
  }
  function apply(mode) {
    root.dataset.theme = mode;
    label(mode);
  }
  function initial() { return stored() || (media && media.matches ? 'dark' : 'light'); }
  apply(initial());
  if (media) media.addEventListener('change', function (e) { if (!stored()) apply(e.matches ? 'dark' : 'light'); });
  window.toggleTheme = function () {
    var next = root.dataset.theme === 'dark' ? 'light' : 'dark';
    try { localStorage.setItem(KEY, next); } catch (e) {}
    apply(next);
  };
  document.addEventListener('click', function (e) {
    var t = e.target && e.target.closest ? e.target.closest('#theme') : null;
    if (t) window.toggleTheme();
  });
  document.addEventListener('DOMContentLoaded', function () { label(root.dataset.theme === 'dark' ? 'dark' : 'light'); });
})();