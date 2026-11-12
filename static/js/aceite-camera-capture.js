/**
 * Captura facial do aceite digital do espelho.
 * Layout alinhado ao terminal de ponto (full-screen, guia oval, barra inferior).
 * getUserMedia so roda no toque do usuario (gesto) para nao falhar no Android/TWA.
 */
(function (global) {
  'use strict';

  var STYLES_ID = 'folha-aceite-camera-styles';
  var CAPTURE_WARMUP_MS = 1000;
  var MAX_CAPTURE_DIMENSION = 1280;

  function ensureStyles() {
    if (document.getElementById(STYLES_ID)) return;
    var style = document.createElement('style');
    style.id = STYLES_ID;
    style.textContent = [
      '.aceite-cam-shell{',
      'position:fixed;inset:0;z-index:10050;',
      'display:flex;flex-direction:column;',
      'background:#050507;color:#f4f4f5;',
      'font-family:Inter,system-ui,-apple-system,sans-serif;',
      '-webkit-user-select:none;user-select:none;',
      '}',
      '.aceite-cam-top{',
      'flex:0 0 auto;display:grid;grid-template-columns:48px 1fr 48px;',
      'align-items:center;gap:10px;',
      'padding:calc(10px + env(safe-area-inset-top,0px)) 14px 10px;',
      'background:linear-gradient(180deg,rgba(5,5,7,.96),rgba(5,5,7,.72));',
      'border-bottom:1px solid rgba(255,255,255,.06);',
      '}',
      '.aceite-cam-icon-btn{',
      'width:44px;height:44px;border:0;border-radius:999px;',
      'background:rgba(255,255,255,.08);color:#fff;',
      'display:inline-flex;align-items:center;justify-content:center;',
      'font-size:20px;line-height:1;touch-action:manipulation;',
      '}',
      '.aceite-cam-icon-btn:active{background:rgba(255,255,255,.14);}',
      '.aceite-cam-title{text-align:center;min-width:0;}',
      '.aceite-cam-title strong{display:block;font-size:14px;font-weight:800;letter-spacing:.01em;}',
      '.aceite-cam-title span{display:block;margin-top:2px;font-size:11px;color:#a1a1aa;font-weight:600;}',
      '.aceite-cam-preview{',
      'position:relative;flex:1 1 auto;min-height:0;',
      'background:#0a0a0c;overflow:hidden;',
      '}',
      '.aceite-cam-video{',
      'width:100%;height:100%;object-fit:cover;',
      'transform:scaleX(-1);background:#000;',
      '}',
      '.aceite-cam-photo{',
      'width:100%;height:100%;object-fit:cover;background:#000;',
      '}',
      '.aceite-cam-photo[hidden],.aceite-cam-video[hidden]{display:none!important;}',
      '.aceite-cam-placeholder{',
      'position:absolute;inset:0;display:grid;place-items:center;',
      'padding:28px 22px;text-align:center;',
      'background:radial-gradient(circle at 50% 35%,rgba(37,99,235,.14),transparent 52%),#0a0a0c;',
      '}',
      '.aceite-cam-placeholder[hidden]{display:none!important;}',
      '.aceite-cam-placeholder-icon{',
      'width:72px;height:72px;border-radius:999px;margin:0 auto 14px;',
      'display:grid;place-items:center;font-size:30px;',
      'background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.08);color:#e4e4e7;',
      '}',
      '.aceite-cam-placeholder h2{',
      'margin:0 0 8px;font-size:18px;font-weight:800;color:#fafafa;',
      '}',
      '.aceite-cam-placeholder p{',
      'margin:0 auto;max-width:300px;font-size:13px;line-height:1.45;color:#a1a1aa;',
      '}',
      '.aceite-cam-guide{',
      'position:absolute;inset:14% 12% 18%;',
      'border:2px solid rgba(255,255,255,.78);border-radius:50%;',
      'box-shadow:0 0 0 999px rgba(0,0,0,.28);',
      'pointer-events:none;opacity:0;transition:opacity .2s ease;',
      '}',
      '.aceite-cam-shell.is-live .aceite-cam-guide{opacity:1;}',
      '.aceite-cam-guide-line{',
      'position:absolute;left:20%;right:20%;top:50%;height:2px;',
      'border-radius:999px;background:#fbbf24;',
      'box-shadow:0 0 16px rgba(251,191,36,.45);',
      'pointer-events:none;opacity:0;transition:opacity .2s ease;',
      '}',
      '.aceite-cam-shell.is-live .aceite-cam-guide-line{opacity:1;}',
      '.aceite-cam-shell.is-review .aceite-cam-guide,',
      '.aceite-cam-shell.is-review .aceite-cam-guide-line{opacity:0;}',
      '.aceite-cam-status{',
      'position:absolute;left:14px;right:14px;bottom:14px;',
      'padding:10px 12px;border-radius:12px;',
      'background:rgba(9,9,11,.78);border:1px solid rgba(255,255,255,.08);',
      'font-size:12px;line-height:1.35;color:#fde68a;',
      'backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);',
      'min-height:0;',
      '}',
      '.aceite-cam-status:empty,.aceite-cam-status[hidden]{display:none!important;}',
      '.aceite-cam-status.is-error{color:#fecaca;border-color:rgba(239,68,68,.35);}',
      '.aceite-cam-bottom{',
      'flex:0 0 auto;',
      'padding:14px 16px calc(14px + env(safe-area-inset-bottom,0px));',
      'background:linear-gradient(0deg,rgba(5,5,7,.98),rgba(5,5,7,.88));',
      'border-top:1px solid rgba(255,255,255,.07);',
      '}',
      '.aceite-cam-hint{',
      'margin:0 0 12px;text-align:center;font-size:12px;line-height:1.4;color:#a1a1aa;',
      '}',
      '.aceite-cam-hint strong{color:#e4e4e7;font-weight:700;}',
      '.aceite-cam-actions{display:grid;gap:10px;}',
      '.aceite-cam-btn{',
      'width:100%;min-height:52px;border:0;border-radius:14px;',
      'font-size:15px;font-weight:800;letter-spacing:.01em;',
      'display:inline-flex;align-items:center;justify-content:center;gap:8px;',
      'touch-action:manipulation;transition:transform .08s ease,opacity .15s ease;',
      '}',
      '.aceite-cam-btn:active{transform:scale(.98);}',
      '.aceite-cam-btn[hidden]{display:none!important;}',
      '.aceite-cam-btn:disabled{opacity:.42;pointer-events:none;}',
      '.aceite-cam-btn-primary{',
      'background:linear-gradient(180deg,#22c55e,#16a34a);color:#052e16;',
      'box-shadow:0 10px 28px rgba(22,163,74,.28);',
      '}',
      '.aceite-cam-btn-capture{',
      'background:linear-gradient(180deg,#3b82f6,#2563eb);color:#fff;',
      'box-shadow:0 10px 28px rgba(37,99,235,.32);',
      'min-height:60px;font-size:16px;',
      '}',
      '.aceite-cam-btn-ghost{',
      'background:transparent;color:#a1a1aa;',
      'border:1px solid rgba(255,255,255,.12);min-height:46px;font-weight:700;',
      '}',
      '@media (min-width:720px){',
      '.aceite-cam-shell{align-items:center;}',
      '.aceite-cam-top,.aceite-cam-preview,.aceite-cam-bottom{width:min(480px,100%);}',
      '.aceite-cam-preview{border-radius:0;}',
      '}',
    ].join('');
    document.head.appendChild(style);
  }

  function icon(name) {
    // SVGs proprios (nao depende de Bootstrap Icons no relatorio standalone)
    var paths = {
      'x-lg': '<path d="M4.2 3.1 12 10.9l7.8-7.8 1.1 1.1L13.1 12l7.8 7.8-1.1 1.1L12 13.1l-7.8 7.8-1.1-1.1L10.9 12 3.1 4.2z"/>',
      'person-bounding-box': '<path d="M2 4a2 2 0 0 1 2-2h2v1.2H4a.8.8 0 0 0-.8.8v2H2V4zm16-2h2a2 2 0 0 1 2 2v2h-1.2V4a.8.8 0 0 0-.8-.8h-2V2zM2 18v2a2 2 0 0 0 2 2h2v-1.2H4a.8.8 0 0 1-.8-.8v-2H2zm18 0h1.2v2a.8.8 0 0 1-.8.8h-2V22h2a2 2 0 0 0 2-2v-2H20zM12 7.2a2.6 2.6 0 1 1 0 5.2 2.6 2.6 0 0 1 0-5.2zm0 6.4c2.5 0 4.6 1.2 5.4 2.9.2.4 0 .9-.4 1.1-.2.1-.4.1-.5 0C15.5 16.7 13.9 16 12 16s-3.5.7-4.5 1.6c-.3.2-.7.2-.9-.1-.3-.3-.4-.7-.2-1.1.8-1.7 2.9-2.9 5.4-2.9z"/>',
      'camera-fill': '<path d="M9.3 4.5 8.2 6H5.5A2.5 2.5 0 0 0 3 8.5v8A2.5 2.5 0 0 0 5.5 19h13a2.5 2.5 0 0 0 2.5-2.5v-8A2.5 2.5 0 0 0 18.5 6h-2.7l-1.1-1.5A1.5 1.5 0 0 0 13.5 4h-2.9a1.5 1.5 0 0 0-1.3.5zM12 9.2a3.8 3.8 0 1 1 0 7.6 3.8 3.8 0 0 1 0-7.6z"/>',
      'camera-video': '<path d="M4.5 6.5A2.5 2.5 0 0 0 2 9v6a2.5 2.5 0 0 0 2.5 2.5h9A2.5 2.5 0 0 0 16 15V9a2.5 2.5 0 0 0-2.5-2.5h-9zm13.1 1.3 3.1-1.8c.5-.3 1.1.1 1.1.7v8.6c0 .6-.6 1-1.1.7l-3.1-1.8V7.8z"/>'
    };
    var d = paths[name] || paths['camera-fill'];
    return (
      '<svg xmlns="http://www.w3.org/2000/svg" width="1.15em" height="1.15em" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">' +
      d +
      '</svg>'
    );
  }

  /**
   * @param {object} [opts]
   * @param {string} [opts.title]
   * @param {string} [opts.subtitle]
   * @returns {Promise<string>} data URL jpeg
   */
  function capturarFotoFacialAceite(opts) {
    opts = opts || {};
    var title = opts.title || 'Ciência do espelho';
    var subtitle = opts.subtitle || 'Foto facial para auditoria';

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return Promise.reject(new Error(
        'Câmera indisponível neste aparelho. Use o app Portal do Funcionário em HTTPS e permita a câmera.'
      ));
    }

    ensureStyles();

    return new Promise(function (resolve, reject) {
      var shell = document.createElement('div');
      shell.className = 'aceite-cam-shell';
      shell.setAttribute('role', 'dialog');
      shell.setAttribute('aria-modal', 'true');
      shell.setAttribute('aria-label', title);

      shell.innerHTML =
        '<div class="aceite-cam-top">' +
          '<button type="button" class="aceite-cam-icon-btn" data-cancel aria-label="Cancelar">' +
            icon('x-lg') +
          '</button>' +
          '<div class="aceite-cam-title">' +
            '<strong></strong><span></span>' +
          '</div>' +
          '<div class="aceite-cam-icon-btn" aria-hidden="true" style="background:transparent;pointer-events:none;">' +
            icon('person-bounding-box') +
          '</div>' +
        '</div>' +
        '<div class="aceite-cam-preview">' +
          '<video class="aceite-cam-video" autoplay playsinline muted></video>' +
          '<img class="aceite-cam-photo" data-photo alt="Prévia da foto capturada" hidden>' +
          '<div class="aceite-cam-placeholder" data-placeholder>' +
            '<div>' +
              '<div class="aceite-cam-placeholder-icon">' + icon('camera-fill') + '</div>' +
              '<h2>Pronto para a foto</h2>' +
              '<p data-help>Toque em <strong>Abrir câmera</strong> e permita o acesso quando o Android pedir. Enquadre <strong>somente o seu rosto</strong> no oval — o sistema confere com a biometria cadastrada.</p>' +
            '</div>' +
          '</div>' +
          '<div class="aceite-cam-guide" aria-hidden="true"></div>' +
          '<div class="aceite-cam-guide-line" aria-hidden="true"></div>' +
          '<div class="aceite-cam-status" data-status hidden></div>' +
        '</div>' +
        '<div class="aceite-cam-bottom">' +
          '<p class="aceite-cam-hint" data-hint>Só o próprio funcionário é aceito. Rosto de outra pessoa será rejeitado.</p>' +
          '<div class="aceite-cam-actions">' +
            '<button type="button" class="aceite-cam-btn aceite-cam-btn-primary" data-open>' +
              icon('camera-video') + '<span>Abrir câmera</span>' +
            '</button>' +
            '<button type="button" class="aceite-cam-btn aceite-cam-btn-capture" data-capture hidden disabled>' +
              icon('camera-fill') + '<span>Capturar foto</span>' +
            '</button>' +
            '<button type="button" class="aceite-cam-btn aceite-cam-btn-primary" data-use hidden>' +
              icon('person-bounding-box') + '<span>Usar esta foto</span>' +
            '</button>' +
            '<button type="button" class="aceite-cam-btn aceite-cam-btn-capture" data-retake hidden>' +
              icon('camera-video') + '<span>Refazer foto</span>' +
            '</button>' +
            '<button type="button" class="aceite-cam-btn aceite-cam-btn-ghost" data-cancel-bottom>Cancelar</button>' +
          '</div>' +
        '</div>';

      shell.querySelector('.aceite-cam-title strong').textContent = title;
      shell.querySelector('.aceite-cam-title span').textContent = subtitle;
      document.body.appendChild(shell);

      var video = shell.querySelector('video');
      var photo = shell.querySelector('[data-photo]');
      var placeholder = shell.querySelector('[data-placeholder]');
      var btnOpen = shell.querySelector('[data-open]');
      var btnCapture = shell.querySelector('[data-capture]');
      var btnUse = shell.querySelector('[data-use]');
      var btnRetake = shell.querySelector('[data-retake]');
      var statusEl = shell.querySelector('[data-status]');
      var helpEl = shell.querySelector('[data-help]');
      var hintEl = shell.querySelector('[data-hint]');
      var stream = null;
      var settled = false;
      var captureReady = false;
      var capturedPhoto = '';
      var readyTimer = null;
      var readyHandler = null;

      function setStatus(msg, isError) {
        if (!msg) {
          statusEl.hidden = true;
          statusEl.textContent = '';
          statusEl.classList.remove('is-error');
          return;
        }
        statusEl.hidden = false;
        statusEl.textContent = msg;
        statusEl.classList.toggle('is-error', !!isError);
      }

      function stop() {
        if (readyTimer) {
          clearTimeout(readyTimer);
          readyTimer = null;
        }
        if (readyHandler) {
          video.removeEventListener('loadeddata', readyHandler);
          video.removeEventListener('canplay', readyHandler);
          readyHandler = null;
        }
        if (stream) {
          stream.getTracks().forEach(function (t) { t.stop(); });
          stream = null;
        }
      }

      function finishReject(err) {
        if (settled) return;
        settled = true;
        stop();
        shell.remove();
        reject(err instanceof Error ? err : new Error(String(err || 'Cancelado')));
      }

      function finishResolve(foto) {
        if (settled) return;
        settled = true;
        stop();
        shell.remove();
        resolve(foto);
      }

      function setCaptureReady(isReady) {
        captureReady = !!isReady;
        btnCapture.disabled = !captureReady;
      }

      function waitForStableFrame() {
        var readySince = 0;
        setCaptureReady(false);
        setStatus('Ajustando foco e iluminação da câmera…');

        if (readyTimer) clearTimeout(readyTimer);
        if (readyHandler) {
          video.removeEventListener('loadeddata', readyHandler);
          video.removeEventListener('canplay', readyHandler);
        }

        function check() {
          if (settled || !stream || video.hidden) return;
          var hasFrame = video.readyState >= 2 && video.videoWidth > 0 && video.videoHeight > 0;
          if (hasFrame) {
            if (!readySince) readySince = Date.now();
            if (Date.now() - readySince >= CAPTURE_WARMUP_MS) {
              readyTimer = null;
              if (readyHandler) {
                video.removeEventListener('loadeddata', readyHandler);
                video.removeEventListener('canplay', readyHandler);
                readyHandler = null;
              }
              setCaptureReady(true);
              setStatus('');
              return;
            }
          } else {
            readySince = 0;
          }
          if (readyTimer) clearTimeout(readyTimer);
          readyTimer = setTimeout(check, 100);
        }

        readyHandler = check;
        video.addEventListener('loadeddata', readyHandler);
        video.addEventListener('canplay', readyHandler);
        check();
      }

      function basicFrameIssue(canvas) {
        // Detecta somente quadros obviamente vazios/pretos antes de enviar.
        // A identidade continua sendo validada exclusivamente pelo servidor.
        try {
          var sample = document.createElement('canvas');
          sample.width = 24;
          sample.height = 24;
          var sampleCtx = sample.getContext('2d', { willReadFrequently: true });
          sampleCtx.drawImage(canvas, 0, 0, sample.width, sample.height);
          var pixels = sampleCtx.getImageData(0, 0, sample.width, sample.height).data;
          var total = 0;
          var darkest = 255;
          var lightest = 0;
          var count = 0;
          for (var i = 0; i < pixels.length; i += 4) {
            var brightness = (pixels[i] * 0.299) + (pixels[i + 1] * 0.587) + (pixels[i + 2] * 0.114);
            total += brightness;
            darkest = Math.min(darkest, brightness);
            lightest = Math.max(lightest, brightness);
            count += 1;
          }
          var average = count ? total / count : 0;
          if (average < 12) return 'A imagem ficou escura. Aguarde a câmera clarear e tente novamente.';
          if (average > 248) return 'A imagem ficou clara demais. Evite luz direta na câmera e tente novamente.';
          if (lightest - darkest < 10) return 'A câmera ainda não formou a imagem. Aguarde um instante e tente novamente.';
        } catch (_qualityError) {
          // Se o navegador não permitir a amostragem, o servidor ainda valida a foto.
        }
        return '';
      }

      shell.querySelectorAll('[data-cancel], [data-cancel-bottom]').forEach(function (btn) {
        btn.addEventListener('click', function () {
          finishReject(new Error('Foto facial cancelada.'));
        });
      });

      btnOpen.addEventListener('click', function () {
        setStatus('Solicitando permissão da câmera…');
        btnOpen.disabled = true;
        navigator.mediaDevices.getUserMedia({
          video: {
            facingMode: { ideal: 'user' },
            width: { ideal: 720 },
            height: { ideal: 960 }
          },
          audio: false
        }).then(function (mediaStream) {
          if (settled) {
            mediaStream.getTracks().forEach(function (track) { track.stop(); });
            return null;
          }
          stream = mediaStream;
          video.srcObject = stream;
          var playResult = video.play();
          return playResult && typeof playResult.then === 'function'
            ? playResult
            : Promise.resolve();
        }).then(function () {
          if (settled || !stream) return;
          shell.classList.add('is-live');
          placeholder.hidden = true;
          btnOpen.hidden = true;
          btnCapture.hidden = false;
          waitForStableFrame();
          if (helpEl) {
            helpEl.innerHTML = 'Centralize o rosto no oval e toque em <strong>Capturar foto</strong>.';
          }
          if (hintEl) {
            hintEl.innerHTML = 'Mantenha o rosto iluminado e olhando para a câmera.';
          }
        }).catch(function (camErr) {
          if (settled) return;
          stop();
          video.srcObject = null;
          btnOpen.disabled = false;
          var name = String((camErr && camErr.name) || '');
          var msg = String((camErr && camErr.message) || camErr || '');
          var denied = /NotAllowed|Permission|Denied|SecurityError/i.test(name + ' ' + msg);
          setStatus(
            denied
              ? 'Permissão negada. Em Ajustes → Apps → Portal do Funcionário → Permissões, ative a Câmera e tente de novo.'
              : 'Não foi possível abrir a câmera. Verifique se outro app não está usando ela.',
            true
          );
        });
      });

      btnCapture.addEventListener('click', function () {
        if (!stream || !captureReady || video.readyState < 2 || !video.videoWidth) {
          setStatus('Aguarde a prévia da câmera e tente capturar de novo.', true);
          return;
        }
        setCaptureReady(false);
        var sourceWidth = video.videoWidth || 720;
        var sourceHeight = video.videoHeight || 960;
        var scale = Math.min(1, MAX_CAPTURE_DIMENSION / Math.max(sourceWidth, sourceHeight));
        var canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.round(sourceWidth * scale));
        canvas.height = Math.max(1, Math.round(sourceHeight * scale));
        var ctx = canvas.getContext('2d');
        // Espelha como a previa (selfie)
        ctx.translate(canvas.width, 0);
        ctx.scale(-1, 1);
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        var issue = basicFrameIssue(canvas);
        if (issue) {
          setStatus(issue, true);
          readyTimer = setTimeout(function () {
            if (!settled && stream && !video.hidden) setCaptureReady(true);
          }, 700);
          return;
        }

        capturedPhoto = canvas.toDataURL('image/jpeg', 0.9);
        photo.src = capturedPhoto;
        photo.hidden = false;
        video.hidden = true;
        shell.classList.add('is-review');
        btnCapture.hidden = true;
        btnUse.hidden = false;
        btnRetake.hidden = false;
        setStatus('Confira se o rosto está nítido, iluminado e inteiro na foto.');
        if (hintEl) hintEl.innerHTML = '<strong>Use a foto</strong> somente se o seu rosto estiver bem visível.';
      });

      btnUse.addEventListener('click', function () {
        if (!capturedPhoto) return;
        finishResolve(capturedPhoto);
      });

      btnRetake.addEventListener('click', function () {
        capturedPhoto = '';
        photo.hidden = true;
        photo.removeAttribute('src');
        video.hidden = false;
        shell.classList.remove('is-review');
        btnUse.hidden = true;
        btnRetake.hidden = true;
        btnCapture.hidden = false;
        if (hintEl) hintEl.innerHTML = 'Mantenha o rosto iluminado e olhando para a câmera.';
        waitForStableFrame();
      });
    });
  }

  global.capturarFotoFacialAceite = capturarFotoFacialAceite;
})(typeof window !== 'undefined' ? window : this);
