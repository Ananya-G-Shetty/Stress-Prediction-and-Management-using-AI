// ============================================
// AYURVEDIC STRESS MANAGEMENT - MAIN JAVASCRIPT
// ============================================

document.addEventListener('DOMContentLoaded', function() {
    // Initialize all components
    initNavbar();
    initUserDropdown();
    initMobileMenu();
    initAlerts();
    initFormValidation();
    initRangeInputs();
    initAnimations();
    initTimeInputs();
});

// ============================================
// NAVBAR SCROLL EFFECT
// ============================================
function initNavbar() {
    const navbar = document.querySelector('.navbar');
    if (!navbar) return;

    let lastScroll = 0;

    window.addEventListener('scroll', () => {
        const currentScroll = window.pageYOffset;

        if (currentScroll > 50) {
            navbar.classList.add('scrolled');
        } else {
            navbar.classList.remove('scrolled');
        }

        lastScroll = currentScroll;
    });
}

// ============================================
// USER DROPDOWN
// ============================================
function initUserDropdown() {
    const dropdown = document.querySelector('.user-dropdown');
    if (!dropdown) return;

    const btn = dropdown.querySelector('.user-btn');
    
    btn.addEventListener('click', (e) => {
        e.stopPropagation();
        dropdown.classList.toggle('open');
    });

    // Close on outside click
    document.addEventListener('click', (e) => {
        if (!dropdown.contains(e.target)) {
            dropdown.classList.remove('open');
        }
    });

    // Close on escape key
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            dropdown.classList.remove('open');
        }
    });
}

// ============================================
// MOBILE MENU
// ============================================
function initMobileMenu() {
    const toggle = document.querySelector('.nav-toggle');
    const menu = document.querySelector('.nav-menu');
    
    if (!toggle || !menu) return;

    toggle.addEventListener('click', () => {
        menu.classList.toggle('open');
        toggle.classList.toggle('active');
        document.body.style.overflow = menu.classList.contains('open') ? 'hidden' : '';
    });

    // Close menu on link click
    const links = menu.querySelectorAll('.nav-link');
    links.forEach(link => {
        link.addEventListener('click', () => {
            menu.classList.remove('open');
            toggle.classList.remove('active');
            document.body.style.overflow = '';
        });
    });
}

// ============================================
// ALERT SYSTEM
// ============================================
function initAlerts() {
    const alerts = document.querySelectorAll('.alert');
    
    alerts.forEach(alert => {
        // Auto dismiss after 5 seconds
        setTimeout(() => {
            dismissAlert(alert);
        }, 5000);

        // Manual dismiss
        const closeBtn = alert.querySelector('.alert-close');
        if (closeBtn) {
            closeBtn.addEventListener('click', () => {
                dismissAlert(alert);
            });
        }
    });
}

function dismissAlert(alert) {
    alert.style.animation = 'slideOut 0.3s ease forwards';
    setTimeout(() => {
        alert.remove();
    }, 300);
}

function showAlert(type, title, message) {
    const container = document.querySelector('.alert-container') || createAlertContainer();
    
    const icons = {
        success: 'https://img.icons8.com/fluency/48/checkmark.png',
        error: 'https://img.icons8.com/fluency/48/cancel.png',
        info: 'https://img.icons8.com/fluency/48/info.png',
        warning: 'https://img.icons8.com/fluency/48/warning-shield.png'
    };

    const alert = document.createElement('div');
    alert.className = `alert alert-${type}`;
    alert.innerHTML = `
        <div class="alert-icon">
            <img src="${icons[type]}" alt="${type}">
        </div>
        <div class="alert-content">
            <div class="alert-title">${title}</div>
            <div class="alert-message">${message}</div>
        </div>
        <button class="alert-close">
            <img src="https://img.icons8.com/fluency/48/delete-sign.png" alt="Close">
        </button>
    `;

    container.appendChild(alert);
    initAlerts();
}

function createAlertContainer() {
    const container = document.createElement('div');
    container.className = 'alert-container';
    document.body.appendChild(container);
    return container;
}

// ============================================
// FORM VALIDATION
// ============================================
function initFormValidation() {
    const forms = document.querySelectorAll('form');
    
    forms.forEach(form => {
        const inputs = form.querySelectorAll('.form-input');
        
        inputs.forEach(input => {
            input.addEventListener('blur', () => {
                validateInput(input);
            });

            input.addEventListener('input', () => {
                if (input.classList.contains('error')) {
                    validateInput(input);
                }
            });
        });

        form.addEventListener('submit', (e) => {
            let isValid = true;
            
            inputs.forEach(input => {
                if (!validateInput(input)) {
                    isValid = false;
                }
            });

            if (!isValid) {
                e.preventDefault();
                showAlert('error', 'Validation Error', 'Please fix the errors in the form.');
            }
        });
    });
}

function validateInput(input) {
    const value = input.value.trim();
    const type = input.type;
    const required = input.hasAttribute('required');
    let isValid = true;
    let errorMessage = '';

    // Remove existing error
    removeError(input);

    if (required && !value) {
        isValid = false;
        errorMessage = 'This field is required';
    } else if (type === 'email' && value && !isValidEmail(value)) {
        isValid = false;
        errorMessage = 'Please enter a valid email address';
    } else if (input.name === 'password' && value && value.length < 6) {
        isValid = false;
        errorMessage = 'Password must be at least 6 characters';
    } else if (input.name === 'confirm_password') {
        const password = document.querySelector('input[name="password"]');
        if (password && value !== password.value) {
            isValid = false;
            errorMessage = 'Passwords do not match';
        }
    } else if (type === 'number' || type === 'range') {
        const min = parseFloat(input.min);
        const max = parseFloat(input.max);
        const numValue = parseFloat(value);

        if (value && (isNaN(numValue) || numValue < min || numValue > max)) {
            isValid = false;
            errorMessage = `Value must be between ${min} and ${max}`;
        }
    } else if (input.name === 'bedtime' || input.name === 'wakeup_time') {
        if (value && !isValidTime(value)) {
            isValid = false;
            errorMessage = 'Please enter a valid time (HH:MM)';
        }
    }

    if (!isValid) {
        showError(input, errorMessage);
    }

    return isValid;
}

function showError(input, message) {
    input.classList.add('error');
    input.style.borderColor = 'var(--stress-high)';
    
    const errorDiv = document.createElement('div');
    errorDiv.className = 'form-error';
    errorDiv.innerHTML = `
        <img src="https://img.icons8.com/fluency/48/error.png" alt="Error" style="width: 14px; height: 14px;">
        ${message}
    `;
    
    input.parentNode.appendChild(errorDiv);
}

function removeError(input) {
    input.classList.remove('error');
    input.style.borderColor = '';
    
    const errorDiv = input.parentNode.querySelector('.form-error');
    if (errorDiv) {
        errorDiv.remove();
    }
}

function isValidEmail(email) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
}

function isValidTime(time) {
    return /^([01]?[0-9]|2[0-3]):[0-5][0-9]$/.test(time);
}

// ============================================
// RANGE INPUT HANDLING
// ============================================
function initRangeInputs() {
    const rangeInputs = document.querySelectorAll('.range-input');
    
    rangeInputs.forEach(input => {
        const valueDisplay = input.parentNode.querySelector('.range-value');
        
        if (valueDisplay) {
            // Set initial value
            updateRangeValue(input, valueDisplay);
            
            // Update on change
            input.addEventListener('input', () => {
                updateRangeValue(input, valueDisplay);
            });
        }

        // Update visual progress
        updateRangeProgress(input);
        input.addEventListener('input', () => {
            updateRangeProgress(input);
        });
    });
}

function updateRangeValue(input, display) {
    display.textContent = input.value;
}

function updateRangeProgress(input) {
    const min = parseFloat(input.min) || 0;
    const max = parseFloat(input.max) || 100;
    const value = parseFloat(input.value);
    const percentage = ((value - min) / (max - min)) * 100;
    
    input.style.background = `linear-gradient(to right, var(--primary-gold) 0%, var(--primary-gold) ${percentage}%, var(--gray-200) ${percentage}%, var(--gray-200) 100%)`;
}

// ============================================
// TIME INPUT HANDLING
// ============================================
function initTimeInputs() {
    const timeInputs = document.querySelectorAll('input[name="bedtime"], input[name="wakeup_time"]');
    
    timeInputs.forEach(input => {
        // Format on blur
        input.addEventListener('blur', () => {
            const value = input.value;
            if (value && !value.includes(':')) {
                // Try to format if just numbers entered
                if (value.length >= 3 && value.length <= 4) {
                    const hours = value.slice(0, -2).padStart(2, '0');
                    const minutes = value.slice(-2);
                    input.value = `${hours}:${minutes}`;
                }
            }
        });

        // Validate on input
        input.addEventListener('input', (e) => {
            let value = e.target.value;
            // Allow only numbers and colon
            value = value.replace(/[^\d:]/g, '');
            e.target.value = value;
        });
    });
}

// ============================================
// SCROLL ANIMATIONS
// ============================================
function initAnimations() {
    const observerOptions = {
        root: null,
        rootMargin: '0px',
        threshold: 0.1
    };

    const observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('animate-in');
                observer.unobserve(entry.target);
            }
        });
    }, observerOptions);

    // Observe elements with animation classes
    const animatedElements = document.querySelectorAll(
        '.feature-card, .dosha-card, .stat-card, .recommendation-card, .stats-card'
    );

    animatedElements.forEach((el, index) => {
        el.style.opacity = '0';
        el.style.transform = 'translateY(30px)';
        el.style.transition = `all 0.5s ease ${index * 0.1}s`;
        observer.observe(el);
    });
}

// Add animate-in class styles dynamically
const style = document.createElement('style');
style.textContent = `
    .animate-in {
        opacity: 1 !important;
        transform: translateY(0) !important;
    }

    @keyframes slideOut {
        from {
            opacity: 1;
            transform: translateX(0);
        }
        to {
            opacity: 0;
            transform: translateX(100px);
        }
    }
`;
document.head.appendChild(style);

// ============================================
// LOADING SPINNER
// ============================================
function showLoading() {
    let overlay = document.querySelector('.spinner-overlay');
    
    if (!overlay) {
        overlay = document.createElement('div');
        overlay.className = 'spinner-overlay';
        overlay.innerHTML = '<div class="spinner"></div>';
        document.body.appendChild(overlay);
    }
    
    requestAnimationFrame(() => {
        overlay.classList.add('active');
    });
}

function hideLoading() {
    const overlay = document.querySelector('.spinner-overlay');
    if (overlay) {
        overlay.classList.remove('active');
    }
}

// ============================================
// FORM SUBMIT WITH LOADING
// ============================================
document.querySelectorAll('form').forEach(form => {
    form.addEventListener('submit', function() {
        const submitBtn = this.querySelector('button[type="submit"]');
        if (submitBtn) {
            submitBtn.disabled = true;
            submitBtn.innerHTML = '<span class="spinner" style="width: 20px; height: 20px; border-width: 2px;"></span> Processing...';
        }
    });
});

// ============================================
// SMOOTH SCROLL FOR ANCHOR LINKS
// ============================================
document.querySelectorAll('a[href^="#"]').forEach(anchor => {
    anchor.addEventListener('click', function(e) {
        const href = this.getAttribute('href');
        if (href === '#') return;
        
        e.preventDefault();
        const target = document.querySelector(href);
        if (target) {
            target.scrollIntoView({
                behavior: 'smooth',
                block: 'start'
            });
        }
    });
});

// ============================================
// COPY TO CLIPBOARD UTILITY
// ============================================
function copyToClipboard(text) {
    navigator.clipboard.writeText(text).then(() => {
        showAlert('success', 'Copied!', 'Text copied to clipboard');
    }).catch(() => {
        showAlert('error', 'Error', 'Failed to copy to clipboard');
    });
}

// ============================================
// FORMAT DATE UTILITY
// ============================================
function formatDate(date) {
    return new Intl.DateTimeFormat('en-US', {
        year: 'numeric',
        month: 'long',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
    }).format(new Date(date));
}

// ============================================
// DEBOUNCE UTILITY
// ============================================
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// ============================================
// THROTTLE UTILITY
// ============================================
function throttle(func, limit) {
    let inThrottle;
    return function(...args) {
        if (!inThrottle) {
            func.apply(this, args);
            inThrottle = true;
            setTimeout(() => inThrottle = false, limit);
        }
    };
}