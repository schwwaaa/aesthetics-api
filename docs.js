const navToggle = document.querySelector('.nav-toggle');
const navLinks = document.querySelector('.nav-links');

navToggle?.addEventListener('click', () => {
  const isOpen = navToggle.getAttribute('aria-expanded') === 'true';
  navToggle.setAttribute('aria-expanded', String(!isOpen));
  navLinks?.classList.toggle('is-open', !isOpen);
});

navLinks?.querySelectorAll('a').forEach((link) => {
  link.addEventListener('click', () => {
    navToggle?.setAttribute('aria-expanded', 'false');
    navLinks.classList.remove('is-open');
  });
});

const docsSidebar = document.querySelector('.docs-sidebar');
const sidebarToggle = document.querySelector('.docs-sidebar-toggle');
sidebarToggle?.addEventListener('click', () => {
  const next = !docsSidebar.classList.contains('is-open');
  docsSidebar.classList.toggle('is-open', next);
  sidebarToggle.setAttribute('aria-expanded', String(next));
});

async function copyCode(button) {
  const host = button.closest('.technical-code, .language-code');
  const code = host?.querySelector('pre')?.innerText.trim();
  if (!code) return;

  try {
    await navigator.clipboard.writeText(code);
    const original = button.textContent;
    button.textContent = 'COPIED';
    button.classList.add('is-copied');
    window.setTimeout(() => {
      button.textContent = original;
      button.classList.remove('is-copied');
    }, 1200);
  } catch (error) {
    button.textContent = 'SELECT';
  }
}

document.querySelectorAll('.docs-copy').forEach((button) => {
  button.addEventListener('click', () => copyCode(button));
});

document.querySelectorAll('[data-code-tabs]').forEach((tabs) => {
  const buttons = [...tabs.querySelectorAll('[data-lang]')];
  const panels = [...tabs.querySelectorAll('[data-code]')];
  buttons.forEach((button) => {
    button.addEventListener('click', () => {
      const language = button.dataset.lang;
      buttons.forEach((item) => item.classList.toggle('is-active', item === button));
      panels.forEach((panel) => panel.classList.toggle('is-active', panel.dataset.code === language));
    });
  });
});

const modeButtons = [...document.querySelectorAll('[data-mode]')];
const modePanels = [...document.querySelectorAll('[data-mode-panel]')];
modeButtons.forEach((button) => {
  button.addEventListener('click', () => {
    const mode = button.dataset.mode;
    modeButtons.forEach((item) => item.classList.toggle('is-active', item === button));
    modePanels.forEach((panel) => panel.classList.toggle('is-active', panel.dataset.modePanel === mode));
  });
});

const trackedSections = [...document.querySelectorAll('.docs-section[id]')];
const sideLinks = [...document.querySelectorAll('.docs-section-nav a')];
const tocLinks = [...document.querySelectorAll('.docs-toc > a')];
const allSpyLinks = [...sideLinks, ...tocLinks];

function setActiveSection(id) {
  allSpyLinks.forEach((link) => {
    link.classList.toggle('is-active', link.getAttribute('href') === `#${id}`);
  });
}

if ('IntersectionObserver' in window) {
  const observer = new IntersectionObserver((entries) => {
    const visible = entries
      .filter((entry) => entry.isIntersecting)
      .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
    if (visible) setActiveSection(visible.target.id);
  }, { rootMargin: '-18% 0px -68% 0px', threshold: [0.05, 0.2, 0.5] });

  trackedSections.forEach((section) => observer.observe(section));
}

sideLinks.forEach((link) => {
  link.addEventListener('click', () => {
    if (window.matchMedia('(max-width: 850px)').matches) {
      docsSidebar.classList.remove('is-open');
      sidebarToggle?.setAttribute('aria-expanded', 'false');
    }
  });
});
