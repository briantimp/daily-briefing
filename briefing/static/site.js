// Listen boxes: play/pause, a seekable track with chapter marks, and "Listen from" links that jump to a story.
(() => {
  const PLAY = 'M7 4.5v15l13-7.5z', PAUSE = 'M6.5 4.5h4v15h-4zM13.5 4.5h4v15h-4z';
  const fmt = t => { t = Math.max(0, Math.floor(t || 0)); return Math.floor(t / 60) + ':' + String(t % 60).padStart(2, '0'); };
  const boxes = [...document.querySelectorAll('.listen')];
  boxes.forEach(box => {
    const A = box.querySelector('audio'), dur = +box.dataset.dur || 0;
    const ch = JSON.parse(box.dataset.chapters || '[]');
    const ic = box.querySelector('.ic'), prog = box.querySelector('.track i'), cur = box.querySelector('.cur'), now = box.querySelector('.now');
    box.seek = t => { A.currentTime = Math.max(0, t); A.play(); };
    box.querySelector('.pp').onclick = () => A.paused ? A.play() : A.pause();
    box.querySelector('.track').onclick = e => {
      const r = e.currentTarget.getBoundingClientRect();
      box.seek((e.clientX - r.left) / r.width * (A.duration || dur));
    };
    A.addEventListener('play', () => { ic.setAttribute('d', PAUSE); boxes.forEach(b => b !== box && b.querySelector('audio').pause()); });
    A.addEventListener('pause', () => ic.setAttribute('d', PLAY));
    A.addEventListener('timeupdate', () => {
      const t = A.currentTime, d = A.duration || dur;
      cur.textContent = fmt(t);
      prog.style.width = (d ? t / d * 100 : 0) + '%';
      if (now && ch.length) { let i = 0; ch.forEach((c, k) => { if (t >= c.start - .05) i = k; }); now.textContent = ch[i].title; }
    });
  });
  document.querySelectorAll('[data-seek]').forEach(b => b.onclick = () => {
    const box = document.getElementById(b.dataset.for);
    if (!box) return;
    box.seek(+b.dataset.seek + .01);
    box.scrollIntoView({ behavior: 'smooth', block: 'center' });
  });
})();
