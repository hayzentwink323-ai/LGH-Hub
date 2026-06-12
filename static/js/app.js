(function () {
  'use strict';

  window.LFG = window.LFG || {};

  LFG.shareUrl = function (url, text) {
    var full = url.indexOf('http') === 0 ? url : window.location.origin + url;
    var message = text || 'Присоединяйся к LFG Hub!';

    if (navigator.share) {
      navigator.share({ title: 'LFG Hub', text: message, url: full }).catch(function () {});
      return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(full).then(function () {
        LFG.toast('Ссылка скопирована в буфер обмена');
      }).catch(function () {
        window.prompt('Скопируйте ссылку:', full);
      });
      return;
    }
    window.prompt('Скопируйте ссылку:', full);
  };

  LFG.toast = function (message) {
    var el = document.createElement('div');
    el.className = 'lfg-toast';
    el.textContent = message;
    document.body.appendChild(el);
    requestAnimationFrame(function () { el.classList.add('is-visible'); });
    setTimeout(function () {
      el.classList.remove('is-visible');
      setTimeout(function () { el.remove(); }, 300);
    }, 2400);
  };

  LFG.openCreateModal = function () {
    var modal = document.getElementById('create-lobby-modal');
    if (modal) {
      modal.classList.add('is-open');
      return;
    }
    window.location.href = '/?create=1';
  };

  LFG.closeCreateModal = function () {
    document.getElementById('create-lobby-modal')?.classList.remove('is-open');
  };

  LFG.togglePanel = function (panelId) {
    var panel = document.getElementById(panelId);
    if (panel) panel.classList.toggle('hidden');
  };

  function initToggles() {
    document.querySelectorAll('[data-toggle-setting]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var key = btn.getAttribute('data-toggle-setting');
        if (!key) return;

        fetch('/api/toggle-setting', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ key: key }),
        })
          .then(function (r) { return r.json(); })
          .then(function (data) {
            if (data.ok) {
              btn.classList.toggle('toggle--on', data.enabled);
            }
          })
          .catch(function () {
            LFG.toast('Не удалось сохранить настройку');
          });
      });
    });
  }

  function initShareButtons() {
    document.querySelectorAll('[data-share-url]').forEach(function (el) {
      el.addEventListener('click', function (e) {
        e.preventDefault();
        LFG.shareUrl(
          el.getAttribute('data-share-url'),
          el.getAttribute('data-share-text') || ''
        );
      });
    });
  }

  function initCreateTriggers() {
    document.querySelectorAll('[data-open-create-modal]').forEach(function (el) {
      el.addEventListener('click', function (e) {
        if (document.getElementById('create-lobby-modal')) {
          e.preventDefault();
          LFG.openCreateModal();
        }
      });
    });

    if (new URLSearchParams(window.location.search).get('create') === '1') {
      LFG.openCreateModal();
      var url = new URL(window.location.href);
      url.searchParams.delete('create');
      window.history.replaceState({}, '', url.pathname + url.search);
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    initToggles();
    initShareButtons();
    initCreateTriggers();
  });
})();
