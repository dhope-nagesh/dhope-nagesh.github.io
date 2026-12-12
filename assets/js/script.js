// Theme & Palette Initial Setup
const savedTheme = localStorage.getItem('theme') || 'light';
const savedPalette = localStorage.getItem('palette') || 'indigo';
document.documentElement.setAttribute('data-theme', savedTheme);
document.documentElement.setAttribute('data-palette', savedPalette);

// Theme Toggle
const themeToggle = document.getElementById('themeToggle');
if (themeToggle) {
    themeToggle.addEventListener('click', () => {
        const current = document.documentElement.getAttribute('data-theme');
        const next = current === 'dark' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', next);
        localStorage.setItem('theme', next);
    });
}

// Palette Switcher
const paletteToggle = document.getElementById('paletteToggle');
const paletteMenu = document.getElementById('paletteMenu');

function updateActivePaletteUI(palette) {
    if (!paletteMenu) return;
    paletteMenu.querySelectorAll('.palette-option').forEach(btn => {
        const val = btn.getAttribute('data-palette-val');
        btn.classList.toggle('active', val === palette);
    });
}

if (paletteToggle && paletteMenu) {
    updateActivePaletteUI(savedPalette);

    paletteToggle.addEventListener('click', (e) => {
        e.stopPropagation();
        const isOpen = paletteMenu.classList.toggle('open');
        paletteToggle.setAttribute('aria-expanded', isOpen);
    });

    paletteMenu.querySelectorAll('.palette-option').forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.stopPropagation();
            const chosen = btn.getAttribute('data-palette-val');
            document.documentElement.setAttribute('data-palette', chosen);
            localStorage.setItem('palette', chosen);
            updateActivePaletteUI(chosen);
            paletteMenu.classList.remove('open');
            paletteToggle.setAttribute('aria-expanded', 'false');
        });
    });

    document.addEventListener('click', (e) => {
        if (!paletteMenu.contains(e.target) && !paletteToggle.contains(e.target)) {
            paletteMenu.classList.remove('open');
            paletteToggle.setAttribute('aria-expanded', 'false');
        }
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && paletteMenu.classList.contains('open')) {
            paletteMenu.classList.remove('open');
            paletteToggle.setAttribute('aria-expanded', 'false');
        }
    });
}

// Mobile Navigation Toggle & Portfolio Dropdown
const navToggle = document.getElementById('navToggle');
const navMenu = document.getElementById('navMenu');
const portfolioDropdown = document.getElementById('portfolioDropdown');
const portfolioToggle = document.getElementById('portfolioToggle');

function closePortfolioDropdown() {
    if (!portfolioDropdown || !portfolioToggle) return;
    portfolioDropdown.classList.remove('open');
    portfolioToggle.setAttribute('aria-expanded', 'false');
}

function closeMobileNav() {
    if (!navMenu || !navToggle) return;
    navMenu.classList.remove('open');
    navToggle.classList.remove('active');
    navToggle.setAttribute('aria-expanded', 'false');
}

if (portfolioDropdown && portfolioToggle) {
    portfolioToggle.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        const isOpen = portfolioDropdown.classList.toggle('open');
        portfolioToggle.setAttribute('aria-expanded', String(isOpen));
    });

    portfolioDropdown.querySelectorAll('.nav-dropdown-item').forEach(item => {
        item.addEventListener('click', () => {
            closePortfolioDropdown();
            closeMobileNav();
        });
    });
}

if (navToggle && navMenu) {
    navToggle.addEventListener('click', (e) => {
        e.stopPropagation();
        const isOpen = navMenu.classList.toggle('open');
        navToggle.classList.toggle('active', isOpen);
        navToggle.setAttribute('aria-expanded', String(isOpen));
    });

    // Close mobile menu on link click
    navMenu.querySelectorAll('.nav-link').forEach(link => {
        link.addEventListener('click', () => {
            closeMobileNav();
            closePortfolioDropdown();
        });
    });

    // Close menus on click outside
    document.addEventListener('click', (e) => {
        if (navMenu.classList.contains('open') && !navMenu.contains(e.target) && !navToggle.contains(e.target)) {
            closeMobileNav();
        }
        if (portfolioDropdown && portfolioDropdown.classList.contains('open') && !portfolioDropdown.contains(e.target)) {
            closePortfolioDropdown();
        }
    });

    // Close menus on Escape key
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            if (portfolioDropdown && portfolioDropdown.classList.contains('open')) {
                closePortfolioDropdown();
            }
            if (navMenu.classList.contains('open')) {
                closeMobileNav();
            }
        }
    });
}

// Navbar scroll effect
const navbar = document.getElementById('navbar');
if (navbar) {
    window.addEventListener('scroll', () => {
        navbar.classList.toggle('scrolled', window.scrollY > 10);
    });
}

// Active nav link on scroll (landing page only)
const isHomePage = Boolean(document.querySelector('section.hero#hero'));
const sections = isHomePage ? document.querySelectorAll('section[id]') : [];
const sectionLinks = document.querySelectorAll('.nav-menu a[href*="#"]');

function matchesSectionHref(link, id) {
    const href = link.getAttribute('href') || '';
    const hashIdx = href.indexOf('#');
    return hashIdx !== -1 && href.slice(hashIdx + 1) === id;
}

function setActiveLink() {
    if (!sections.length) return;
    const scrollY = window.scrollY + 100;
    const atBottom = (window.innerHeight + window.scrollY) >= (document.body.offsetHeight - 50);

    if (atBottom) {
        const lastId = sections[sections.length - 1].getAttribute('id');
        sectionLinks.forEach(link => {
            link.classList.toggle('active', matchesSectionHref(link, lastId));
        });
        return;
    }

    let activeId = '';
    sections.forEach(section => {
        const top = section.offsetTop - 100;
        const bottom = top + section.offsetHeight;
        if (scrollY >= top && scrollY < bottom) {
            activeId = section.getAttribute('id');
        }
    });

    sectionLinks.forEach(link => {
        link.classList.toggle('active', Boolean(activeId) && matchesSectionHref(link, activeId));
    });
}

if (sections.length > 0) {
    window.addEventListener('scroll', setActiveLink);
}

// Fade-in animation on scroll
const observerOptions = {
    threshold: 0.1,
    rootMargin: '0px 0px -50px 0px'
};

const observer = new IntersectionObserver((entries) => {
    entries.forEach(entry => {
        if (entry.isIntersecting) {
            entry.target.classList.add('visible');
        }
    });
}, observerOptions);

// Add fade-in class to animatable elements
document.querySelectorAll('.timeline-item, .project-card, .skill-category, .edu-card, .cert-card, #blogs .blog-card, .contact-card, .about-content, .about-stats .stat').forEach(el => {
    el.classList.add('fade-in');
    observer.observe(el);
});
