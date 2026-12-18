(function () {
  if (window.lucide) {
    window.lucide.createIcons();
  }

  // Smooth scroll for Explore Features
  const exploreBtn = document.getElementById("explore-btn");
  if (exploreBtn) {
    exploreBtn.addEventListener("click", (e) => {
      e.preventDefault();
      document.getElementById("features")?.scrollIntoView({ behavior: "smooth" });
    });
  }

  // GSAP entrance animations
  if (window.gsap) {
    gsap.from(".hero-copy > *", {
      y: 22,
      opacity: 0,
      duration: 0.75,
      stagger: 0.1,
      ease: "power3.out",
    });
    gsap.from(".sphere-stage", {
      scale: 0.9,
      opacity: 0,
      duration: 0.95,
      delay: 0.2,
      ease: "power3.out",
    });
  }

  // Background floating particles
  const pCanvas = document.getElementById("particles-canvas");
  if (pCanvas) {
    const ctx = pCanvas.getContext("2d");
    let width = (pCanvas.width = window.innerWidth);
    let height = (pCanvas.height = window.innerHeight);

    const particles = Array.from({ length: 65 }, () => ({
      x: Math.random() * width,
      y: Math.random() * height,
      vx: (Math.random() - 0.5) * 0.35,
      vy: (Math.random() - 0.5) * 0.35,
      r: Math.random() * 1.8 + 0.6,
      color: ["#8B5CF6", "#3B82F6", "#06B6D4", "#EC4899"][Math.floor(Math.random() * 4)],
    }));

    window.addEventListener("resize", () => {
      width = pCanvas.width = window.innerWidth;
      height = pCanvas.height = window.innerHeight;
    });

    function animateParticles() {
      ctx.clearRect(0, 0, width, height);
      for (const p of particles) {
        p.x += p.vx;
        p.y += p.vy;
        if (p.x < 0) p.x = width;
        if (p.x > width) p.x = 0;
        if (p.y < 0) p.y = height;
        if (p.y > height) p.y = 0;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fillStyle = p.color;
        ctx.globalAlpha = 0.55;
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      requestAnimationFrame(animateParticles);
    }
    animateParticles();
  }

  // 3D-style Fibonacci Glowing Financial Sphere
  const sCanvas = document.getElementById("sphere-canvas");
  if (sCanvas) {
    const sCtx = sCanvas.getContext("2d");
    const w = sCanvas.width;
    const h = sCanvas.height;
    const cx = w / 2;
    const cy = h / 2;
    const radius = 128;

    const totalPts = 220;
    const goldenAngle = Math.PI * (3 - Math.sqrt(5));
    const points = [];
    for (let i = 0; i < totalPts; i++) {
      const y = 1 - (i / (totalPts - 1)) * 2;
      const rAtY = Math.sqrt(1 - y * y);
      const theta = goldenAngle * i;
      points.push({
        x: Math.cos(theta) * rAtY,
        y: y,
        z: Math.sin(theta) * rAtY,
        hue: i % 3 === 0 ? "#8B5CF6" : i % 3 === 1 ? "#3B82F6" : "#06B6D4",
      });
    }

    let angleY = 0;
    let angleX = 0.25;
    let targetTiltX = 0.25;

    window.addEventListener("mousemove", (e) => {
      const ny = (e.clientY / window.innerHeight - 0.5) * 0.5;
      targetTiltX = 0.25 + ny;
    });

    function drawSphere() {
      sCtx.clearRect(0, 0, w, h);
      angleY += 0.008;
      angleX += (targetTiltX - angleX) * 0.05;

      const cosY = Math.cos(angleY);
      const sinY = Math.sin(angleY);
      const cosX = Math.cos(angleX);
      const sinX = Math.sin(angleX);

      // Core inner glow
      const grad = sCtx.createRadialGradient(cx - 24, cy - 28, 12, cx, cy, radius * 1.1);
      grad.addColorStop(0, "rgba(6, 182, 212, 0.32)");
      grad.addColorStop(0.5, "rgba(139, 92, 246, 0.14)");
      grad.addColorStop(1, "rgba(8, 9, 13, 0)");
      sCtx.beginPath();
      sCtx.arc(cx, cy, radius * 1.05, 0, Math.PI * 2);
      sCtx.fillStyle = grad;
      sCtx.fill();

      const projected = points.map((pt) => {
        const x1 = pt.x * cosY - pt.z * sinY;
        const z1 = pt.z * cosY + pt.x * sinY;
        const y2 = pt.y * cosX - z1 * sinX;
        const z2 = z1 * cosX + pt.y * sinX;
        const scale = 320 / (320 - z2 * radius * 0.55);
        return {
          sx: cx + x1 * radius * scale,
          sy: cy + y2 * radius * scale,
          z: z2,
          scale,
          hue: pt.hue,
        };
      });

      projected.sort((a, b) => a.z - b.z);

      // Connect nearby front points subtly
      sCtx.lineWidth = 0.7;
      for (let i = 0; i < projected.length; i++) {
        const a = projected[i];
        if (a.z < -0.2) continue;
        for (let j = i + 1; j < Math.min(i + 8, projected.length); j++) {
          const b = projected[j];
          const dx = a.sx - b.sx;
          const dy = a.sy - b.sy;
          const dist = Math.hypot(dx, dy);
          if (dist < 44) {
            sCtx.strokeStyle = "rgba(56, 189, 248, 0.18)";
            sCtx.beginPath();
            sCtx.moveTo(a.sx, a.sy);
            sCtx.lineTo(b.sx, b.sy);
            sCtx.stroke();
          }
        }
      }

      for (const p of projected) {
        const alpha = Math.max(0.18, Math.min(0.98, (p.z + 1.1) / 2));
        const dotR = Math.max(1.2, 2.7 * p.scale * (p.z > 0 ? 1.15 : 0.75));
        sCtx.beginPath();
        sCtx.arc(p.sx, p.sy, dotR, 0, Math.PI * 2);
        sCtx.fillStyle = p.hue;
        sCtx.globalAlpha = alpha;
        sCtx.fill();
      }
      sCtx.globalAlpha = 1;

      // Center emblem text inside sphere
      sCtx.font = "700 12px 'JetBrains Mono', monospace";
      sCtx.fillStyle = "rgba(244, 246, 251, 0.92)";
      sCtx.textAlign = "center";
      sCtx.fillText("EXPENSE TRACKER", cx, cy + 4);

      requestAnimationFrame(drawSphere);
    }
    drawSphere();
  }
})();
