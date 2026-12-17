(function () {
  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function formatDate(isoStr) {
    if (!isoStr) return '—';
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return isoStr;
    return d.toLocaleDateString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    });
  }

  function formatBytes(bytes) {
    if (!bytes && bytes !== 0) return '—';
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
  }

  function showToast(message, type = 'info') {
    const container = document.getElementById('sh-toast-container');
    if (!container) return;
    const bgMap = {
      success: 'text-bg-success',
      error: 'text-bg-danger',
      warning: 'text-bg-warning',
      info: 'text-bg-dark',
    };
    const cls = bgMap[type] || 'text-bg-dark';
    const wrapper = document.createElement('div');
    wrapper.className = `toast align-items-center ${cls} border-0`;
    wrapper.setAttribute('role', 'alert');
    wrapper.setAttribute('aria-live', 'assertive');
    wrapper.setAttribute('aria-atomic', 'true');
    wrapper.innerHTML = `
      <div class="d-flex">
        <div class="toast-body">${escapeHtml(message)}</div>
        <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button>
      </div>
    `;
    container.appendChild(wrapper);
    const toast = new bootstrap.Toast(wrapper, { delay: 4500 });
    toast.show();
    wrapper.addEventListener('hidden.bs.toast', () => wrapper.remove());
  }

  async function api(url, options = {}) {
    const opts = { ...options };
    opts.headers = { ...(options.headers || {}) };
    opts.credentials = 'same-origin';

    const method = (opts.method || 'GET').toUpperCase();
    if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
      opts.headers['X-CSRF-Token'] = getCsrfToken();
    }
    if (opts.body && !(opts.body instanceof FormData) && !opts.headers['Content-Type']) {
      opts.headers['Content-Type'] = 'application/json';
      if (typeof opts.body !== 'string') {
        opts.body = JSON.stringify(opts.body);
      }
    }

    const res = await fetch(url, opts);
    let data = {};
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) {
      data = await res.json();
    } else {
      const txt = await res.text();
      data = { message: txt };
    }
    if (!res.ok) {
      throw new Error(data.error || data.message || `Request failed (${res.status})`);
    }
    return data;
  }

  function setButtonLoading(btn, isLoading, loadingText = 'Working...') {
    if (!btn) return;
    if (isLoading) {
      btn.dataset.origHtml = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>${escapeHtml(loadingText)}`;
    } else {
      btn.disabled = false;
      if (btn.dataset.origHtml) {
        btn.innerHTML = btn.dataset.origHtml;
      }
    }
  }

  function scoreClass(score) {
    if (score === null || score === undefined) return '';
    if (score >= 75) return 'sh-score-high';
    if (score >= 50) return 'sh-score-mid';
    return 'sh-score-low';
  }

  async function refreshNotificationBadge() {
    const badge = document.getElementById('sh-notif-count');
    const menuList = document.getElementById('sh-notif-dropdown-list');
    if (!badge) return;
    try {
      const data = await api('/api/notifications');
      const count = data.unread_count || 0;
      if (count > 0) {
        badge.textContent = count > 99 ? '99+' : String(count);
        badge.classList.remove('d-none');
      } else {
        badge.classList.add('d-none');
      }
      if (menuList) {
        const items = (data.notifications || []).slice(0, 5);
        if (!items.length) {
          menuList.innerHTML = '<div class="px-3 py-2 text-muted small">No notifications yet.</div>';
        } else {
          menuList.innerHTML = items
            .map(
              (n) => `
              <a href="${escapeHtml(n.link_url || '/notifications')}" class="dropdown-item py-2 border-bottom text-wrap">
                <div class="d-flex justify-content-between align-items-center gap-2">
                  <strong class="small ${n.is_read ? 'text-muted fw-normal' : 'text-dark'}">${escapeHtml(n.title)}</strong>
                  <span class="text-muted" style="font-size:0.72rem">${formatDate(n.created_at)}</span>
                </div>
                <div class="small text-muted text-truncate" style="max-width:260px">${escapeHtml(n.message)}</div>
              </a>`
            )
            .join('');
        }
      }
    } catch (_) {
      // Ignore silent background polling failure
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    const logoutBtns = document.querySelectorAll('.js-logout-btn');
    logoutBtns.forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.preventDefault();
        try {
          await api('/api/auth/logout', { method: 'POST' });
          window.location.href = '/login';
        } catch (err) {
          showToast(err.message, 'error');
        }
      });
    });

    if (document.getElementById('sh-notif-count')) {
      refreshNotificationBadge();
    }
  });

  window.SmartHire = {
    api,
    escapeHtml,
    formatDate,
    formatBytes,
    showToast,
    setButtonLoading,
    scoreClass,
    refreshNotificationBadge,
  };
})();
