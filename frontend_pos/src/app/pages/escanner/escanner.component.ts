import { Component, ViewChild, ElementRef, AfterViewInit, OnDestroy, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { BarcodeScannerSession, listScannerCameras, refocusScannerCamera, startBarcodeScanner } from '../../utils/barcode-camera';

@Component({
  selector: 'app-escanner',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
    <div class="scanner-page">
      <div class="scanner-header">
        <h2>Escáner POS</h2>
        <p>Lectura continua de QR y códigos de barras</p>
      </div>
      <div class="pair-panel" *ngIf="!sessionId">
        <label for="pair-code">Código mostrado en el POS</label>
        <input id="pair-code" maxlength="8" autocomplete="one-time-code" [(ngModel)]="pairingCode" (ngModelChange)="pairingCode = pairingCode.toUpperCase()" placeholder="ABC123">
        <button (click)="vincular()" [disabled]="pairingCode.trim().length < 6 || pairing">{{ pairing ? 'Vinculando…' : 'Vincular con caja' }}</button>
        <small *ngIf="errorMsg">{{ errorMsg }}</small>
      </div>
      <div class="scanner-view" *ngIf="sessionId" (click)="reenfocar()" title="Toca para reenfocar">
        <video #video autoplay playsinline muted></video>
        <div class="scanner-frame" [class.refocusing]="refocusing"><span></span></div>
        <div class="focus-tip">Toca para reenfocar</div>
      </div>
      <div *ngIf="sessionId" class="scanner-status" [class.success]="ultimoBarcode" [class.error]="errorMsg">
        @if (ultimoBarcode) {
          <span>Escaneado: {{ ultimoBarcode }}</span>
        } @else if (errorMsg) {
          <span>{{ errorMsg }}</span>
        } @else {
          <span>{{ focusMessage }}</span>
        }
      </div>
      <div class="scanner-footer" *ngIf="sessionId">
        <select *ngIf="cameras.length > 1" [(ngModel)]="selectedDeviceId" (ngModelChange)="cambiarCamara()" aria-label="Seleccionar cámara">
          <option *ngFor="let camera of cameras; let i = index" [value]="camera.deviceId">{{ camera.label || ('Cámara ' + (i + 1)) }}</option>
        </select>
        <button *ngIf="controls?.torchSupported" (click)="alternarLinterna()">{{ torchOn ? 'Apagar linterna' : 'Encender linterna' }}</button>
        <label *ngIf="controls?.zoomSupported" class="zoom-control">Zoom
          <input type="range" [min]="controls?.zoomMin || 1" [max]="controls?.zoomMax || 1" step="0.1" [(ngModel)]="zoomValue" (ngModelChange)="ajustarZoom($event)">
        </label>
        <button (click)="alternarEscaneo()">{{ running ? 'Pausar' : 'Reanudar' }}</button>
        <button class="secondary" (click)="desvincular()">Cambiar caja</button>
      </div>
    </div>
  `,
  styles: [`
    * { margin: 0; padding: 0; box-sizing: border-box; }
    .scanner-page {
      width: 100vw; height: 100vh; background: #000;
      display: flex; flex-direction: column;
      font-family: sans-serif;
    }
    .scanner-header {
      padding: 16px; text-align: center; background: #111;
      h2 { color: #fff; font-size: 1.1rem; margin-bottom: 4px; }
      p { color: #888; font-size: 0.85rem; }
    }
    .scanner-view {
      flex: 1; position: relative; overflow: hidden; cursor: crosshair;
      video { width: 100%; height: 100%; object-fit: cover; }
    }
    .pair-panel { flex: 1; display: grid; place-content: center; gap: 12px; padding: 24px; color: #fff; text-align: center; }
    .pair-panel input { width: min(80vw, 280px); padding: 14px; border: 2px solid #555; border-radius: 10px; background: #111; color: #fff; text-align: center; font-size: 1.5rem; font-weight: 800; letter-spacing: .18em; text-transform: uppercase; }
    .pair-panel button { padding: 12px; border: none; border-radius: 8px; background: #FD7B41; color: #fff; font-weight: 700; }
    .pair-panel small { color: #fca5a5; }
    .scanner-frame {
      position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%);
      width: min(84vw, 420px); height: clamp(130px, 34vw, 190px);
      border: 2px solid rgba(253, 123, 65, 0.9); border-radius: 10px;
      box-shadow: 0 0 0 9999px rgba(0,0,0,0.4);
      pointer-events: none;
    }
    .scanner-frame span { position: absolute; left: 8%; right: 8%; top: 50%; height: 2px; background: #FD7B41; box-shadow: 0 0 9px #FD7B41; animation: scan-line 1.8s ease-in-out infinite alternate; }
    .scanner-frame.refocusing { border-color: #fff; animation: focus-pulse .42s ease-out; }
    .focus-tip { pointer-events: none; position: absolute; left: 50%; bottom: 12px; transform: translateX(-50%); padding: 6px 10px; border-radius: 999px; color: #eee; background: rgba(0,0,0,.62); font-size: .74rem; white-space: nowrap; }
    .scanner-status {
      padding: 12px 16px; text-align: center; background: #111; color: #888;
      font-size: 0.9rem; font-family: monospace;
      transition: background 0.3s;
      &.success { background: #064e3b; color: #6ee7b7; }
      &.error { background: #7f1d1d; color: #fca5a5; }
    }
    .scanner-footer {
      padding: 12px; text-align: center; background: #111;
      button, select {
        padding: 10px 24px; border: none; border-radius: 8px;
        background: #FD7B41; color: #fff; font-size: 0.9rem; cursor: pointer;
      }
      select { max-width: min(80vw, 280px); background: #242424; }
      .secondary { background: #374151; }
      .zoom-control { display: flex; align-items: center; gap: 8px; color: #ddd; }
      .zoom-control input { accent-color: #fd7b41; }
    }
    @keyframes scan-line { from { transform: translateY(-48px); } to { transform: translateY(48px); } }
    @keyframes focus-pulse { 50% { transform: translate(-50%, -50%) scale(.94); box-shadow: 0 0 0 9999px rgba(0,0,0,.4), 0 0 26px rgba(255,255,255,.65); } }
  `]
})
export class EscannerComponent implements AfterViewInit, OnDestroy {
  @ViewChild('video') videoEl!: ElementRef<HTMLVideoElement>;

  private http = inject(HttpClient);
  controls: BarcodeScannerSession | null = null;
  running = false;
  cameras: MediaDeviceInfo[] = [];
  selectedDeviceId = '';
  torchOn = false;
  zoomValue = 1;
  private lastCode = '';
  private lastAt = 0;
  private sending = false;
  pairingCode = '';
  pairing = false;
  sessionId = '';

  ultimoBarcode = '';
  errorMsg = '';
  focusMessage = 'Preparando enfoque…';
  refocusing = false;

  ngAfterViewInit() {
    this.sessionId = localStorage.getItem('remote_scanner_session_id') || '';
    if (this.sessionId) setTimeout(() => this.iniciar(), 0);
  }

  ngOnDestroy() {
    this.detener();
  }

  async iniciar() {
    if (this.running) return;
    this.errorMsg = '';
    this.ultimoBarcode = '';

    try {
      const host = window.location.hostname;
      if (!window.isSecureContext && host !== 'localhost' && host !== '127.0.0.1') {
        this.errorMsg = 'La cámara requiere HTTPS o localhost';
        return;
      }
      const video = this.videoEl.nativeElement;
      this.running = true;

      this.controls = await startBarcodeScanner(video, {
        deviceId: this.selectedDeviceId || undefined,
        onResult: result => this.procesarLectura(result.text, result.format),
        onError: error => console.warn('[Escáner remoto]', error),
      });
      this.selectedDeviceId = this.controls.deviceId || this.selectedDeviceId;
      this.zoomValue = this.controls.zoomCurrent || this.controls.zoomMin || 1;
      this.cameras = await listScannerCameras();
      this.focusMessage = this.controls.focusSupported
        ? `Listo (${this.controls.engine}) · toca si se ve borroso`
        : `Listo (${this.controls.engine}) · apunta al QR o código de barras`;
    } catch (e: any) {
      this.detener();
      if (e.name === 'NotAllowedError' || e.name === 'PermissionDeniedError') this.errorMsg = 'Permiso de cámara denegado';
      else if (e.name === 'NotFoundError' || e.name === 'DevicesNotFoundError') this.errorMsg = 'No se encontró cámara';
      else if (e.name === 'NotReadableError' || e.name === 'TrackStartError') this.errorMsg = 'Cámara en uso por otra aplicación';
      else this.errorMsg = 'Error al iniciar cámara';
    }
  }

  vincular() {
    const pairingCode = this.pairingCode.trim().toUpperCase();
    if (pairingCode.length < 6 || this.pairing) return;
    this.pairing = true;
    this.errorMsg = '';
    this.http.post<any>('/scanner/sesiones/vincular', { pairing_code: pairingCode }).subscribe({
      next: session => {
        this.pairing = false;
        this.sessionId = String(session.id || '');
        localStorage.setItem('remote_scanner_session_id', this.sessionId);
        setTimeout(() => this.iniciar(), 0);
      },
      error: (error) => {
        this.pairing = false;
        this.errorMsg = error?.error?.detail || 'No se pudo vincular con el POS';
      },
    });
  }

  desvincular() {
    this.detener();
    this.sessionId = '';
    this.pairingCode = '';
    this.errorMsg = '';
    localStorage.removeItem('remote_scanner_session_id');
  }

  private procesarLectura(raw: string, format: string) {
    const barcode = (raw || '').trim();
    if (barcode.length < 3 || barcode.length > 50 || this.sending) return;
    const now = Date.now();
    if (barcode === this.lastCode && now - this.lastAt < 1500) return;
    this.lastCode = barcode;
    this.lastAt = now;
    this.ultimoBarcode = `${format || 'Código'}: ${barcode}`;
    this.enviarBarcode(barcode, format);
  }

  private enviarBarcode(barcode: string, formato: string) {
    this.sending = true;
    this.http.post('/scanner/enviar', { barcode, formato, session_id: this.sessionId }).subscribe({
      next: () => {
        this.sending = false;
        if (typeof navigator.vibrate === 'function') navigator.vibrate(35);
        setTimeout(() => {
          if (this.running) this.ultimoBarcode = '';
        }, 900);
      },
      error: (error) => {
        this.sending = false;
        if (error?.status === 403 || error?.status === 410) {
          this.desvincular();
          this.errorMsg = 'La vinculación venció. Ingresa el nuevo código del POS.';
          return;
        }
        this.errorMsg = 'Error al enviar al POS';
      },
    });
  }

  private detenerVideo(video: HTMLVideoElement) {
    try {
      if (video?.srcObject) {
        (video.srcObject as MediaStream).getTracks().forEach(t => t.stop());
        video.srcObject = null;
      }
    } catch { /* ignore */ }
  }

  private detener() {
    this.running = false;
    try { this.controls?.stop(); } catch { /* ignore */ }
    this.controls = null;
    this.torchOn = false;
    this.detenerVideo(this.videoEl?.nativeElement);
  }

  async reenfocar() {
    if (!this.running || this.refocusing) return;
    this.refocusing = true;
    this.focusMessage = 'Reenfocando cámara…';
    const focused = await refocusScannerCamera(this.videoEl.nativeElement);
    this.focusMessage = focused ? 'Enfoque ajustado' : 'Mantén el código estable dentro del marco';
    setTimeout(() => this.refocusing = false, 420);
  }

  async alternarLinterna() {
    if (!this.controls?.torchSupported) return;
    const next = !this.torchOn;
    if (await this.controls.setTorch(next)) this.torchOn = next;
  }

  async ajustarZoom(value: number) {
    if (await this.controls?.setZoom(Number(value))) this.zoomValue = Number(value);
  }

  cambiarCamara() {
    this.detener();
    void this.iniciar();
  }

  alternarEscaneo() {
    if (this.running) this.detener();
    else void this.iniciar();
  }
}
