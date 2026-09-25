/**
 * APP.JS — Premium SaaS School Management UI Framework
 * Reusable components: Modal, Toast, Skeleton, Tabs, Dropdown,
 * Search, Pagination, SortableTable, Counter, PasswordToggle,
 * FileUpload, Confirm, Sidebar, MultiStep, Export, Copy
 */
const App = (function () {
  'use strict';

  /* ============================================= */
  /* UTILITY HELPERS                               */
  /* ============================================= */

  const $$ = (sel, ctx) => Array.from((ctx || document).querySelectorAll(sel));

  function delegate(sel, event, fn) {
    document.addEventListener(event, function (e) {
      var target = e.target.closest(sel);
      if (target) fn.call(target, e);
    });
  }

  function trapFocus(container, e) {
    var focusable = $$(
      'a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])',
      container
    );
    if (!focusable.length) return;
    var first = focusable[0];
    var last = focusable[focusable.length - 1];
    if (e.key === 'Tab') {
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  }

  /* ============================================= */
  /* TOAST NOTIFICATIONS                           */
  /* ============================================= */

  var Toast = {
    _container: null,

    _getContainer: function () {
      if (!this._container) {
        this._container = document.getElementById('toast-container');
        if (!this._container) {
          this._container = document.createElement('div');
          this._container.id = 'toast-container';
          this._container.className = 'toast-container';
          document.body.appendChild(this._container);
        }
      }
      return this._container;
    },

    _show: function (title, message, type, duration) {
      var el = document.createElement('div');
      el.className = 'toast toast-' + type;
      el.innerHTML =
        '<div class="toast-icon"><svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg></div>' +
        '<div class="toast-content">' +
        '<strong class="toast-title">' + this._escape(title) + '</strong>' +
        (message ? '<span class="toast-message">' + this._escape(message) + '</span>' : '') +
        '</div>' +
        '<button class="toast-close" onclick="App.Toast.dismiss(this.parentElement)"><svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button>';
      this._getContainer().appendChild(el);
      if (duration > 0) {
        setTimeout(function () { this.dismiss(el); }.bind(this), duration);
      }
      return el;
    },

    _escape: function (str) {
      var d = document.createElement('div');
      d.appendChild(document.createTextNode(str));
      return d.innerHTML;
    },

    success: function (title, message, duration) {
      return this._show(title, message || '', 'success', duration || 4000);
    },
    error: function (title, message, duration) {
      return this._show(title, message || '', 'error', duration || 6000);
    },
    info: function (title, message, duration) {
      return this._show(title, message || '', 'info', duration || 4000);
    },
    warning: function (title, message, duration) {
      return this._show(title, message || '', 'warning', duration || 5000);
    },

    dismiss: function (el) {
      if (!el || !el.parentNode) return;
      el.classList.add('toast-leaving');
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 300);
    },
    clear: function () {
      var c = this._getContainer();
      c.innerHTML = '';
    },
  };

  /* ============================================= */
  /* MODAL                                         */
  /* ============================================= */

  var Modal = {
    _stack: [],

    show: function (opts) {
      opts = opts || {};
      var id = opts.id || 'm' + Math.random().toString(36).slice(2, 9);
      var title = opts.title || '';
      var size = opts.size || '';
      var footer = opts.footer || '';
      var closable = opts.closable !== false;

      var overlay = document.createElement('div');
      overlay.className = 'modal-overlay' + (size ? ' modal-' + size : '');
      overlay.id = 'modal-' + id;
      overlay.setAttribute('role', 'dialog');
      overlay.setAttribute('aria-modal', 'true');
      if (title) overlay.setAttribute('aria-label', title);

      overlay.innerHTML =
        '<div class="modal"' + (opts.width ? ' style="max-width:' + opts.width + '"' : '') + '>' +
        '<div class="modal-header">' +
        '<h3>' + title + '</h3>' +
        (closable ? '<button class="modal-close" data-modal-close aria-label="Fermer"><svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button>' : '') +
        '</div>' +
        '<div class="modal-body">' + (opts.content || '') + '</div>' +
        (footer ? '<div class="modal-footer">' + footer + '</div>' : '') +
        '</div>';

      document.body.appendChild(overlay);
      requestAnimationFrame(function () { overlay.classList.add('show'); });

      this._stack.push({ id: id, overlay: overlay, onClose: opts.onClose || null });

      if (closable) {
        overlay.addEventListener('click', function (e) {
          if (e.target === overlay) this.close(id);
        }.bind(this));
        overlay.addEventListener('keydown', function (e) {
          if (e.key === 'Escape') this.close(id);
        }.bind(this));
      }

      overlay.addEventListener('keydown', function (e) { trapFocus(overlay.querySelector('.modal'), e); });

      setTimeout(function () {
        var firstInput = overlay.querySelector('input, textarea, select, button, [tabindex]:not([tabindex="-1"])');
        if (firstInput) firstInput.focus();
      }, 100);

      return id;
    },

    close: function (id) {
      for (var i = 0; i < this._stack.length; i++) {
        if (this._stack[i].id === id) {
          var entry = this._stack[i];
          entry.overlay.classList.remove('show');
          this._stack.splice(i, 1);
          setTimeout(function () {
            if (entry.overlay.parentNode) entry.overlay.parentNode.removeChild(entry.overlay);
            if (typeof entry.onClose === 'function') entry.onClose();
          }, 250);
          return;
        }
      }
    },

    closeAll: function () {
      while (this._stack.length) this.close(this._stack[0].id);
    },

    confirm: function (opts) {
      opts = opts || {};
      var type = opts.type || 'warning';
      var title = opts.title || 'Confirmer';
      var message = opts.message || 'Etes-vous sur ?';
      var confirmText = opts.confirmText || 'Confirmer';
      var cancelText = opts.cancelText || 'Annuler';
      var dangerClass = type === 'danger' ? 'btn-danger' : '';

      var content =
        '<div class="confirm-icon confirm-' + type + '">' +
        '<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
        (type === 'danger'
          ? '<circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/>'
          : type === 'info'
          ? '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>'
          : '<path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>') +
        '</svg></div>' +
        '<div class="confirm-title">' + this._escape(title) + '</div>' +
        '<div class="confirm-text">' + this._escape(message) + '</div>';

      var footer =
        '<button class="btn cancel-confirm">' + cancelText + '</button>' +
        '<button class="btn btn-primary ' + dangerClass + ' do-confirm">' + confirmText + '</button>';

      var modalId = this.show({ title: '', content: content, footer: footer, size: 'sm', closable: false });

      setTimeout(function () {
        var overlay = document.getElementById('modal-' + modalId);
        if (!overlay) return;
        overlay.querySelector('.do-confirm').addEventListener('click', function () {
          Modal.close(modalId);
          if (typeof opts.onConfirm === 'function') opts.onConfirm();
        });
        overlay.querySelector('.cancel-confirm').addEventListener('click', function () {
          Modal.close(modalId);
          if (typeof opts.onCancel === 'function') opts.onCancel();
        });
      }, 50);

      return modalId;
    },

    _escape: function (str) {
      var d = document.createElement('div');
      d.appendChild(document.createTextNode(str));
      return d.innerHTML;
    },
  };

  /* ============================================= */
  /* SKELETON LOADING PLACEHOLDERS                 */
  /* ============================================= */

  var Skeleton = {
    show: function (container, type, count) {
      var el = typeof container === 'string' ? document.querySelector(container) : container;
      if (!el) return;
      count = count || 1;
      var html = '';
      for (var i = 0; i < count; i++) {
        if (type === 'table') {
          html += '<div class="skeleton-table-row">' +
            '<div class="skeleton skeleton-text"></div>' +
            '<div class="skeleton skeleton-text skeleton-text-sm"></div>' +
            '<div class="skeleton skeleton-text"></div>' +
            '<div class="skeleton skeleton-text skeleton-text-sm"></div>' +
            '<div class="skeleton skeleton-text skeleton-text-sm"></div></div>';
        } else if (type === 'card') {
          html += '<div class="skeleton skeleton-card" style="margin-bottom:0.75rem"></div>';
        } else if (type === 'list') {
          html += '<div style="display:flex;gap:0.75rem;align-items:center;padding:0.5rem 0">' +
            '<div class="skeleton skeleton-avatar"></div>' +
            '<div style="flex:1">' +
            '<div class="skeleton skeleton-text"></div>' +
            '<div class="skeleton skeleton-text skeleton-text-sm"></div></div></div>';
        } else {
          html += '<div class="skeleton skeleton-text" style="margin-bottom:0.5rem"></div>';
        }
      }
      el.innerHTML = html;
    },
    hide: function (container) {
      var el = typeof container === 'string' ? document.querySelector(container) : container;
      if (el) el.innerHTML = '';
    },
  };

  /* ============================================= */
  /* TABS                                          */
  /* ============================================= */

  var Tabs = {
    init: function (container) {
      var els = typeof container === 'string' ? $$(container) : [container];
      els.forEach(function (el) {
        if (el._tabsInitialized) return;
        el._tabsInitialized = true;
        var tabs = $$('.tab', el);
        var panels = $$('.tab-panel', el);
        tabs.forEach(function (tab) {
          tab.addEventListener('click', function () {
            var target = tab.getAttribute('data-tab');
            tabs.forEach(function (t) { t.classList.remove('active'); });
            tab.classList.add('active');
            panels.forEach(function (p) {
              p.classList.remove('active');
              if (!target || p.id === target || p.getAttribute('data-tab') === target) p.classList.add('active');
            });
          });
        });
      });
    },
  };

  /* ============================================= */
  /* DROPDOWN                                      */
  /* ============================================= */

  var Dropdown = {
    init: function (container) {
      var els = typeof container === 'string' ? $$(container + ' .dropdown') : $$('.dropdown');
      els.forEach(function (el) {
        if (el._dropdownInit) return;
        el._dropdownInit = true;
        var trigger = el.querySelector('.dropdown-trigger');
        var menu = el.querySelector('.dropdown-menu');
        if (!trigger || !menu) return;
        trigger.addEventListener('click', function (e) {
          e.preventDefault();
          e.stopPropagation();
          Dropdown.closeAll();
          if (!menu.classList.contains('show')) menu.classList.add('show');
        });
      });
    },
    closeAll: function () {
      $$('.dropdown-menu.show').forEach(function (m) { m.classList.remove('show'); });
    },
    toggle: function (el) { el.classList.toggle('show'); },
  };

  /* ============================================= */
  /* SEARCH / FILTER                               */
  /* ============================================= */

  var Search = {
    init: function (inputSelector, itemSelector, options) {
      options = options || {};
      var input = typeof inputSelector === 'string' ? document.querySelector(inputSelector) : inputSelector;
      if (!input) return;
      var items = options.items || function () { return $$(itemSelector || '.searchable-item'); };
      var filterFn = options.filter || function (item, query) {
        return (item.textContent || item.innerText).toLowerCase().indexOf(query.toLowerCase()) !== -1;
      };
      input.addEventListener('input', function () {
        var query = input.value.trim();
        var list = items();
        list.forEach(function (item) {
          item.style.display = (!query || filterFn(item, query)) ? '' : 'none';
        });
        if (list.filter(function(i){return i.style.display !== 'none';}).length === 0 && options.onEmpty) options.onEmpty(query);
        if (options.onResult) options.onResult(query);
      });
    },
    filterTable: function (input, tableSelector) {
      this.init(input, tableSelector + ' tbody tr', {
        filter: function (row, query) {
          var text = '';
          row.querySelectorAll('td').forEach(function (td) { text += td.textContent + ' '; });
          return text.toLowerCase().indexOf(query.toLowerCase()) !== -1;
        },
      });
    },
  };

  /* ============================================= */
  /* PAGINATION                                    */
  /* ============================================= */

  var Pagination = {
    init: function (opts) {
      opts = opts || {};
      var container = typeof opts.container === 'string' ? document.querySelector(opts.container) : opts.container;
      if (!container) return;
      var items = opts.items || $$('.pagination-item', container);
      var perPage = opts.perPage || 10;

      function render(currentPage) {
        var totalPages = Math.ceil(items.length / perPage) || 1;
        var start = (currentPage - 1) * perPage;
        var end = start + perPage;

        items.forEach(function (item, i) { item.style.display = i >= start && i < end ? '' : 'none'; });

        var paginationEl = container.classList.contains('pagination') ? container : container.querySelector('.pagination');
        if (!paginationEl) return;

        var info = paginationEl.querySelector('.pagination-info');
        if (info) info.textContent = (start + 1) + '-' + Math.min(end, items.length) + ' sur ' + items.length;

        var pages = paginationEl.querySelector('.pagination-pages');
        if (!pages) return;
        pages.innerHTML = '';

        var prevBtn = document.createElement('button');
        prevBtn.className = 'pagination-btn';
        prevBtn.disabled = currentPage === 1;
        prevBtn.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg>';
        prevBtn.addEventListener('click', function () { if (currentPage > 1) render(currentPage - 1); });
        pages.appendChild(prevBtn);

        for (var i = 1; i <= Math.min(totalPages, 10); i++) {
          (function (page) {
            var btn = document.createElement('button');
            btn.className = 'pagination-btn' + (page === currentPage ? ' active' : '');
            btn.textContent = page;
            btn.addEventListener('click', function () { render(page); });
            pages.appendChild(btn);
          })(i);
        }

        var nextBtn = document.createElement('button');
        nextBtn.className = 'pagination-btn';
        nextBtn.disabled = currentPage === totalPages || totalPages === 0;
        nextBtn.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>';
        nextBtn.addEventListener('click', function () { if (currentPage < totalPages) render(currentPage + 1); });
        pages.appendChild(nextBtn);

        if (opts.onPageChange) opts.onPageChange(currentPage, totalPages);
      }

      render(1);
    },
  };

  /* ============================================= */
  /* SORTABLE TABLE                                */
  /* ============================================= */

  var SortableTable = {
    init: function (tableSelector) {
      $$(tableSelector || '.sortable-table').forEach(function (table) {
        var headers = $$('th.sortable', table);
        var tbody = table.querySelector('tbody');
        if (!tbody) return;
        headers.forEach(function (header) {
          header.addEventListener('click', function () {
            var col = Array.from(header.parentNode.children).indexOf(header);
            var rows = Array.from(tbody.querySelectorAll('tr'));
            var isAsc = header.classList.contains('asc');
            headers.forEach(function (h) { h.classList.remove('asc', 'desc'); });
            header.classList.add(isAsc ? 'desc' : 'asc');

            rows.sort(function (a, b) {
              var aText = (a.children[col] ? a.children[col].textContent : '').trim();
              var bText = (b.children[col] ? b.children[col].textContent : '').trim();
              var aNum = parseFloat(aText.replace(/[^0-9.-]/g, ''));
              var bNum = parseFloat(bText.replace(/[^0-9.-]/g, ''));
              var cmp = isNaN(aNum) || isNaN(bNum) ? aText.localeCompare(bText) : aNum - bNum;
              return isAsc ? -cmp : cmp;
            });

            rows.forEach(function (row) { tbody.appendChild(row); });
          });
        });
      });
    },
  };

  /* ============================================= */
  /* ANIMATED COUNTERS                             */
  /* ============================================= */

  var Counter = {
    init: function (selector, opts) {
      opts = opts || {};
      $$(selector || '.animated-counter').forEach(function (el) {
        var target = parseFloat(el.getAttribute('data-target') || el.textContent.replace(/[^0-9.]/g, '') || 0);
        var suffix = el.getAttribute('data-suffix') || opts.suffix || '';
        var prefix = el.getAttribute('data-prefix') || opts.prefix || '';
        var duration = parseInt(el.getAttribute('data-duration')) || opts.duration || 1500;
        var decimals = opts.decimals || 0;

        el.textContent = prefix + '0' + suffix;
        var startTime = null;

        function step(timestamp) {
          if (!startTime) startTime = timestamp;
          var progress = Math.min((timestamp - startTime) / duration, 1);
          var eased = 1 - Math.pow(1 - progress, 3);
          var current = Math.round(target * eased * Math.pow(10, decimals)) / Math.pow(10, decimals);
          el.textContent = prefix + current.toLocaleString('fr-FR', { minimumFractionDigits: decimals }) + suffix;
          if (progress < 1) requestAnimationFrame(step);
        }

        var observer = new IntersectionObserver(function (entries) {
          entries.forEach(function (entry) {
            if (entry.isIntersecting) {
              requestAnimationFrame(step);
              observer.unobserve(el);
            }
          });
        }, { threshold: 0.3 });
        observer.observe(el);
      });
    },
  };

  /* ============================================= */
  /* PASSWORD TOGGLE                               */
  /* ============================================= */

  var PasswordToggle = {
    init: function (container) {
      var els = typeof container === 'string' ? $$(container + ' .pw-toggle') : $$('.pw-toggle');
      els.forEach(function (btn) {
        btn.addEventListener('click', function () {
          var input = btn.parentElement.querySelector('input');
          if (!input) return;
          var isPassword = input.type === 'password';
          input.type = isPassword ? 'text' : 'password';
          btn.innerHTML = isPassword
            ? '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>'
            : '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>';
        });
      });
    },
  };

  /* ============================================= */
  /* FILE / IMAGE UPLOAD PREVIEW                   */
  /* ============================================= */

  var FileUpload = {
    init: function (selector) {
      $$(selector || '.file-drop').forEach(function (dropzone) {
        var input = dropzone.querySelector('input[type="file"]');
        var preview = dropzone.querySelector('.file-preview-list') || (dropzone.parentElement ? dropzone.parentElement.querySelector('.file-preview-list') : null);
        var circlePreview = dropzone.closest('.photo-upload') ? dropzone.closest('.photo-upload').querySelector('.img-preview-circle') : null;

        if (!input) return;

        dropzone.addEventListener('click', function () { input.click(); });
        input.addEventListener('change', function () { handleFiles(input.files); });
        dropzone.addEventListener('dragover', function (e) { e.preventDefault(); dropzone.classList.add('dragover'); });
        dropzone.addEventListener('dragleave', function () { dropzone.classList.remove('dragover'); });
        dropzone.addEventListener('drop', function (e) {
          e.preventDefault();
          dropzone.classList.remove('dragover');
          if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; handleFiles(e.dataTransfer.files); }
        });

        function handleFiles(files) {
          if (!files.length) return;
          if (circlePreview) {
            var file = files[0];
            if (file.type.startsWith('image/')) {
              var reader = new FileReader();
              reader.onload = function (e) {
                circlePreview.innerHTML = '<img src="' + e.target.result + '" alt="Preview">' +
                  '<div class="img-overlay"><svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg></div>';
              };
              reader.readAsDataURL(file);
            }
            return;
          }
          if (preview) {
            preview.innerHTML = '';
            Array.from(files).forEach(function (file) {
              var size = file.size > 1048576 ? (file.size / 1048576).toFixed(1) + ' MB' : Math.round(file.size / 1024) + ' KB';
              var item = document.createElement('div');
              item.className = 'file-preview';
              item.innerHTML =
                '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="flex-shrink:0;color:var(--muted)"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>' +
                '<span class="file-preview-name">' + file.name + '</span>' +
                '<span class="file-preview-size">' + size + '</span>' +
                '<button type="button" class="file-preview-remove" onclick="this.parentElement.remove()"><svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button>';
              preview.appendChild(item);
            });
          }
        }
      });
    },
  };

  /* ============================================= */
  /* MOBILE SIDEBAR                                */
  /* ============================================= */

  var Sidebar = {
    _init: false,
    init: function () {
      if (this._init) return;
      this._init = true;
      var sidebar = document.querySelector('.sidebar');
      var toggle = document.querySelector('.sidebar-toggle');
      if (!sidebar) return;
      var backdrop = document.createElement('div');
      backdrop.className = 'sidebar-backdrop';
      document.body.appendChild(backdrop);

      function closeSidebar() {
        sidebar.classList.remove('mobile-open');
        backdrop.classList.remove('show');
      }

      if (toggle) toggle.addEventListener('click', function () {
        sidebar.classList.toggle('mobile-open');
        backdrop.classList.toggle('show');
      });

      backdrop.addEventListener('click', closeSidebar);
      sidebar.querySelectorAll('.nav-item').forEach(function (item) {
        item.addEventListener('click', function () { if (window.innerWidth <= 900) closeSidebar(); });
      });
      window.addEventListener('resize', function () { if (window.innerWidth > 900) closeSidebar(); });
    },
  };

  /* ============================================= */
  /* BOTTOM NAVIGATION (mobile)                    */
  /* ============================================= */

  var BottomNav = {
    init: function () {
      var nav = document.querySelector('.bottom-nav');
      if (!nav) return;
      var items = nav.querySelectorAll('.bottom-nav-item');
      items.forEach(function (item) {
        item.addEventListener('click', function () {
          items.forEach(function (i) { i.classList.remove('active'); });
          item.classList.add('active');
        });
      });
      var path = window.location.pathname;
      items.forEach(function (item) {
        var href = item.getAttribute('href');
        if (href && path.indexOf(href) === 0) item.classList.add('active');
      });
    },
  };

  /* ============================================= */
  /* MULTI-STEP FORM                               */
  /* ============================================= */

  var MultiStepForm = {
    init: function (container) {
      var el = typeof container === 'string' ? document.querySelector(container) : container;
      if (!el || el._msInit) return;
      el._msInit = true;
      var steps = $$('.step-content', el);
      var stepIndicators = $$('.form-step', el);
      var currentStep = 0;

      function showStep(index) {
        steps.forEach(function (s, i) { s.classList.toggle('active', i === index); });
        stepIndicators.forEach(function (s, i) {
          s.classList.remove('active', 'completed');
          if (i < index) s.classList.add('completed');
          if (i === index) s.classList.add('active');
        });
        currentStep = index;
      }

      el.querySelectorAll('.btn-next').forEach(function (btn) {
        btn.addEventListener('click', function () { if (currentStep < steps.length - 1) showStep(currentStep + 1); });
      });
      el.querySelectorAll('.btn-prev').forEach(function (btn) {
        btn.addEventListener('click', function () { if (currentStep > 0) showStep(currentStep - 1); });
      });
      showStep(0);
    },
  };

  /* ============================================= */
  /* EXPORT (CSV/Excel)                           */
  /* ============================================= */

  var Export = {
    csv: function (tableOrSelector, filename) {
      var table = typeof tableOrSelector === 'string' ? document.querySelector(tableOrSelector) : tableOrSelector;
      if (!table) return;
      filename = filename || 'export.csv';
      var rows = [];
      $$('tr', table).forEach(function (tr) {
        var cells = [];
        $$('th, td', tr).forEach(function (td) { cells.push('"' + (td.textContent || '').trim().replace(/"/g, '""') + '"'); });
        rows.push(cells.join(','));
      });
      var blob = new Blob(['\uFEFF' + rows.join('\n')], { type: 'text/csv;charset=utf-8;' });
      var link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(link.href);
      Modal._escape && Toast.success('Export reussi', 'Fichier ' + filename + ' telecharge');
    },
    excel: function (tableOrSelector, filename) { this.csv(tableOrSelector, filename || 'export.xls'); },
    copy: function (tableOrSelector, label) {
      var table = typeof tableOrSelector === 'string' ? document.querySelector(tableOrSelector) : tableOrSelector;
      if (!table) return;
      var lines = [];
      $$('tr', table).forEach(function (tr) {
        var cells = [];
        $$('th, td', tr).forEach(function (td) { cells.push((td.textContent || '').trim()); });
        lines.push(cells.join('\t'));
      });
      var text = lines.join('\n');
      function done() { Toast.success('Copie', 'Tableau copie dans le presse-papier'); }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done);
      } else {
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
        done();
      }
    },
    print: function (tableOrSelector, title) {
      var table = typeof tableOrSelector === 'string' ? document.querySelector(tableOrSelector) : tableOrSelector;
      if (!table) return;
      var w = window.open('', '_blank', 'width=900,height=700');
      if (!w) return;
      w.document.write('<!DOCTYPE html><html><head><title>' + (title || 'Export') + '</title>');
      w.document.write('<style>body{font-family:Arial,Helvetica,sans-serif;padding:24px;color:#111}h2{margin:0 0 16px;font-size:18px}table{border-collapse:collapse;width:100%;font-size:12px}th,td{border:1px solid #ccc;padding:6px 8px;text-align:left}th{background:#f5f5f5;font-weight:700}@media print{body{padding:0}}</style>');
      w.document.write('</head><body>');
      w.document.write('<h2>' + (title || 'Export') + '</h2>');
      w.document.write(table.outerHTML);
      w.document.write('</body></html>');
      w.document.close();
      w.focus();
      setTimeout(function () { w.print(); }, 250);
    },
    pdf: function (tableOrSelector, filename, title) {
      if (typeof pdfMake === 'undefined') { Toast.error('PDF', 'Bibliotheque PDF indisponible'); return; }
      var table = typeof tableOrSelector === 'string' ? document.querySelector(tableOrSelector) : tableOrSelector;
      if (!table) return;
      var body = [];
      $$('tr', table).forEach(function (tr) {
        var cells = [];
        $$('th, td', tr).forEach(function (td) {
          cells.push({ text: (td.textContent || '').trim(), style: td.tagName === 'TH' ? 'th' : 'td' });
        });
        body.push(cells);
      });
      var doc = {
        content: [
          { text: title || 'Export', style: 'header' },
          { table: { headerRows: 1, body: body } }
        ],
        styles: {
          header: { fontSize: 16, bold: true, margin: [0, 0, 0, 12] },
          th: { bold: true, fillColor: '#f1f1f1' },
          td: {}
        },
        defaultStyle: { fontSize: 9 }
      };
      pdfMake.createPdf(doc).download(filename || 'export.pdf');
    },
  };

  /* ============================================= */
  /* COPY TO CLIPBOARD                             */
  /* ============================================= */

  var CopyToClipboard = {
    init: function (selector) {
      delegate(selector || '[data-copy]', 'click', function () {
        var text = this.getAttribute('data-copy') || this.textContent;
        if (navigator.clipboard) {
          navigator.clipboard.writeText(text).then(function () { Toast.success('Copie', 'Texte copie'); });
        } else {
          var ta = document.createElement('textarea');
          ta.value = text;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          document.execCommand('copy');
          document.body.removeChild(ta);
          Toast.success('Copie', 'Texte copie');
        }
      });
    },
  };

  /* ============================================= */
  /* DARK MODE TOGGLE                              */
  /* ============================================= */

  var Theme = {
    _key: 'preferred-theme',

    init: function () {
      var saved = localStorage.getItem(this._key);
      var prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;

      if (saved === 'dark') {
        document.documentElement.classList.add('dark-mode');
      } else if (saved === 'light') {
        document.documentElement.classList.remove('dark-mode');
      } else if (prefersDark) {
        document.documentElement.classList.add('dark-mode');
      }

      this._updateMetaTheme();
      this._updateButtonIcon();
    },

    toggle: function () {
      var isDark = document.documentElement.classList.toggle('dark-mode');
      localStorage.setItem(this._key, isDark ? 'dark' : 'light');
      this._updateMetaTheme();
      this._updateButtonIcon();
      return isDark;
    },

    _updateMetaTheme: function () {
      var meta = document.querySelector('meta[name="theme-color"]');
      if (!meta) {
        meta = document.createElement('meta');
        meta.name = 'theme-color';
        document.head.appendChild(meta);
      }
      meta.content = document.documentElement.classList.contains('dark-mode') ? '#0f0f0f' : '#ffffff';
    },

    _updateButtonIcon: function () {
      var btns = document.querySelectorAll('.theme-toggle');
      var isDark = document.documentElement.classList.contains('dark-mode');
      btns.forEach(function (btn) {
        btn.innerHTML = isDark
          ? '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>'
          : '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';
      });
    },
  };

  /* ============================================= */
  /* SIDEBAR GROUP TOGGLE (nav-group click)        */
  /* ============================================= */

  var SidebarGroup = {
    init: function () {
      document.querySelectorAll('.nav-group-header').forEach(function (header) {
        header.addEventListener('click', function (e) {
          e.preventDefault();
          var group = header.closest('.nav-group');
          if (group) group.classList.toggle('open');
        });
      });
    },
  };



  /* ============================================= */
  /* STICKY TABLE HEADER                           */
  /* ============================================= */

  var StickyHeader = {
    init: function () {
      $$('.table-wrap.sticky').forEach(function (wrap) {
        var headers = wrap.querySelectorAll('table th');
        headers.forEach(function (th) {
          th.style.position = 'sticky';
          th.style.top = '0';
          th.style.zIndex = '10';
          th.style.background = 'var(--bg-subtle)';
        });
      });
    },
  };

  /* ============================================= */
  /* FLOATING LABELS INIT                         */
  /* ============================================= */

  function initFloatingLabels(container) {
    $$('.floating-group input, .floating-group textarea, .floating-group select', container).forEach(function (el) {
      if (el.value) el.setAttribute('placeholder', ' ');
      el.addEventListener('blur', function () {
        if (el.value) el.setAttribute('placeholder', ' '); else el.removeAttribute('placeholder');
      });
    });
  }

  /* ============================================= */
  /* LUCIDE ICON REINIT HELPER                     */
  /* ============================================= */

  function reinitIcons() {
    if (window.lucide && typeof lucide.createIcons === 'function') lucide.createIcons();
  }

  /* ============================================= */
  /* INITIALIZATION                                */
  /* ============================================= */

  function init() {
    Sidebar.init();
    SidebarGroup.init();
    BottomNav.init();
    Theme.init();
    $$('[data-search-target]').forEach(function (input) {
      Search.filterTable(input, input.getAttribute('data-search-target'));
    });
    SortableTable.init();
    Tabs.init(document);
    Dropdown.init(document);
    PasswordToggle.init(document);
    FileUpload.init();
    Counter.init();
    $$('.multi-step-form').forEach(function (el) { MultiStepForm.init(el); });
    initFloatingLabels(document);
    StickyHeader.init();
    CopyToClipboard.init();
    $$('.alert-auto').forEach(function (alert) {
      setTimeout(function () {
        alert.style.opacity = '0';
        alert.style.transform = 'translateY(-8px)';
        alert.style.transition = 'all 0.3s ease';
        setTimeout(function () { if (alert.parentNode) alert.parentNode.removeChild(alert); }, 300);
      }, 5000);
    });
    reinitIcons();
  }

  /* ============================================= */
  /* DOCUMENT CLICK TO CLOSE DROPDOWNS            */
  /* ============================================= */

  document.addEventListener('click', function () { Dropdown.closeAll(); });

  /* ============================================= */
  /* PUBLIC API                                    */
  /* ============================================= */

  return {
    Modal: Modal,
    Toast: Toast,
    Skeleton: Skeleton,
    Tabs: Tabs,
    Dropdown: Dropdown,
    Search: Search,
    Pagination: Pagination,
    SortableTable: SortableTable,
    Counter: Counter,
    PasswordToggle: PasswordToggle,
    FileUpload: FileUpload,
    Sidebar: Sidebar,
    SidebarGroup: SidebarGroup,
    MultiStepForm: MultiStepForm,
    Export: Export,
    CopyToClipboard: CopyToClipboard,
    StickyHeader: StickyHeader,
    Theme: Theme,
    init: init,
    reinitIcons: reinitIcons,
  };
})();

/* Auto-init on DOM ready */
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', App.init);
} else {
  App.init();
}
