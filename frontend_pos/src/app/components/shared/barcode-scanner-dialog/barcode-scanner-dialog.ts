import { AfterViewInit, Component, ElementRef, OnDestroy, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatDialogRef } from '@angular/material/dialog';
import {
  BarcodeScannerSession,
  listScannerCameras,
  refocusScannerCamera,
  startBarcodeScanner,
} from '../../../utils/barcode-camera';

@Component({
  selector: 'app-barcode-scanner-dialog',
  standalone: true,
  imports: [CommonModule, MatButtonModule, MatIconModule],
  template: `
    <div class="scanner-dialog">
      <div class="scanner-head">
        <div>
          <strong>Escanear código</strong>
          <span>QR o código de barras</span>
        </div>
        <div class="scanner-actions">
          <button *ngIf="cameras.length > 1" type="button" mat-icon-button (click)="cambiarCamara()" aria-label="Cambiar cámara" title="Cambiar cámara">
            <mat-icon>cameraswitch</mat-icon>
          </button>
          <button *ngIf="controls?.torchSupported" type="button" mat-icon-button (click)="alternarLinterna()" [attr.aria-label]="torchOn ? 'Apagar linterna' : 'Encender linterna'" title="Linterna">
            <mat-icon>{{ torchOn ? 'flashlight_off' : 'flashlight_on' }}</mat-icon>
          </button>
          <button type="button" mat-icon-button (click)="cerrar()" aria-label="Cerrar">
          <mat-icon>close</mat-icon>
          </button>
        </div>
      </div>

      <div class="scanner-view" (click)="reenfocarCamara()" title="Toca para reenfocar">
        <video #video autoplay playsinline muted></video>
        <div class="scanner-frame" [class.refocusing]="refocusing"><span></span></div>
        <div class="focus-tip"><mat-icon>center_focus_strong</mat-icon>Toca para reenfocar</div>
      </div>

      <div class="scanner-status" [class.error]="error">
        <mat-icon>{{ error ? 'error_outline' : 'qr_code_scanner' }}</mat-icon>
        <span>{{ mensaje }}</span>
        <button *ngIf="error" type="button" class="retry" (click)="reintentar($event)">Reintentar</button>
      </div>
      <div class="zoom-control" *ngIf="controls?.zoomSupported">
        <mat-icon>zoom_in</mat-icon>
        <input type="range" [min]="controls?.zoomMin || 1" [max]="controls?.zoomMax || 1" step="0.1" [value]="zoomValue" (input)="ajustarZoom($event)" aria-label="Zoom de cámara">
      </div>
    </div>
  `,
  styles: [`
    .scanner-dialog { width: min(94vw, 460px); background: #050505; color: white; overflow: hidden; }
    .scanner-head { min-height: 54px; padding: 10px 12px; display: flex; align-items: center; justify-content: space-between; background: #111827; }
    .scanner-head strong { display: block; font-size: 0.98rem; }
    .scanner-head span { display: block; color: #9ca3af; font-size: 0.78rem; margin-top: 2px; }
    .scanner-head button { color: white; }
    .scanner-actions { display: flex; align-items: center; }
    .scanner-view { position: relative; height: min(70vh, 420px); min-height: 280px; background: #000; overflow: hidden; cursor: crosshair; }
    video { width: 100%; height: 100%; object-fit: cover; }
    .scanner-frame { pointer-events: none; position: absolute; top: 50%; left: 50%; width: min(82vw, 350px); height: min(38vw, 170px); min-height: 125px; transform: translate(-50%, -50%); border: 2px solid rgba(253, 123, 65, 0.9); border-radius: 12px; box-shadow: 0 0 0 9999px rgba(0,0,0,0.35), 0 0 20px rgba(253,123,65,.18); }
    .scanner-frame span { position: absolute; left: 8%; right: 8%; top: 50%; height: 2px; background: #FD7B41; box-shadow: 0 0 9px #FD7B41; animation: scan-line 1.8s ease-in-out infinite alternate; }
    .scanner-frame.refocusing { animation: focus-pulse .42s ease-out; border-color: #fff; }
    .focus-tip { pointer-events: none; position: absolute; left: 50%; bottom: 12px; transform: translateX(-50%); display: flex; align-items: center; gap: 5px; padding: 5px 9px; border-radius: 999px; color: #e5e7eb; background: rgba(0,0,0,.62); font-size: .72rem; white-space: nowrap; }
    .focus-tip mat-icon { width: 15px; height: 15px; font-size: 15px; }
    .scanner-status { min-height: 44px; padding: 10px 12px; display: flex; align-items: center; justify-content: center; gap: 8px; background: #111; color: #d1d5db; font-size: 0.84rem; font-weight: 700; }
    .scanner-status mat-icon { color: #22c55e; font-size: 19px; width: 19px; height: 19px; }
    .scanner-status.error { color: #fecaca; background: #3f0b0b; }
    .scanner-status.error mat-icon { color: #f87171; }
    .retry { margin-left: auto; padding: 5px 9px; border: 1px solid #f87171; border-radius: 7px; color: #fff; background: transparent; cursor: pointer; }
    .zoom-control { display: flex; align-items: center; gap: 8px; padding: 6px 14px 10px; background: #111; }
    .zoom-control mat-icon { color: #fd7b41; }
    .zoom-control input { width: 100%; accent-color: #fd7b41; }
    @keyframes scan-line { from { transform: translateY(-48px); } to { transform: translateY(48px); } }
    @keyframes focus-pulse { 50% { transform: translate(-50%, -50%) scale(.94); box-shadow: 0 0 0 9999px rgba(0,0,0,.35), 0 0 26px rgba(255,255,255,.65); } }
    @media (max-width: 420px) { .scanner-frame { width: 84vw; height: 145px; } }
  `]
})
export class BarcodeScannerDialog implements AfterViewInit, OnDestroy {
  @ViewChild('video') videoEl!: ElementRef<HTMLVideoElement>;

  mensaje = 'Solicitando permiso de cámara...';
  error = false;
  refocusing = false;

  controls: BarcodeScannerSession | null = null;
  cameras: MediaDeviceInfo[] = [];
  torchOn = false;
  zoomValue = 1;
  private selectedDeviceId: string | undefined;
  private closed = false;
  private lastCode = '';
  private lastAt = 0;

  constructor(private dialogRef: MatDialogRef<BarcodeScannerDialog, string>) {}

  ngAfterViewInit() {
    this.iniciar();
  }

  ngOnDestroy() {
    this.detener();
  }

  cerrar() {
    this.closed = true;
    this.detener();
    this.dialogRef.close();
  }

  async alternarLinterna() {
    if (!this.controls?.torchSupported) return;
    const next = !this.torchOn;
    if (await this.controls.setTorch(next)) this.torchOn = next;
  }

  async cambiarCamara() {
    if (this.cameras.length < 2) return;
    const currentIndex = this.cameras.findIndex(camera => camera.deviceId === this.selectedDeviceId);
    this.selectedDeviceId = this.cameras[(currentIndex + 1 + this.cameras.length) % this.cameras.length].deviceId;
    this.detener();
    this.closed = false;
    this.mensaje = 'Cambiando cámara…';
    await this.iniciar();
  }

  async ajustarZoom(event: Event) {
    const value = Number((event.target as HTMLInputElement).value);
    if (await this.controls?.setZoom(value)) this.zoomValue = value;
  }

  async reenfocarCamara() {
    if (this.error || this.closed || this.refocusing) return;
    this.refocusing = true;
    this.mensaje = 'Reenfocando cámara…';
    const focused = await refocusScannerCamera(this.videoEl.nativeElement);
    this.mensaje = focused ? 'Enfoque ajustado. Mantén el código dentro del marco' : 'Mantén el código estable dentro del marco';
    setTimeout(() => this.refocusing = false, 420);
  }

  reintentar(event: Event) {
    event.stopPropagation();
    this.detener();
    this.closed = false;
    this.error = false;
    this.mensaje = 'Solicitando permiso de cámara...';
    void this.iniciar();
  }

  private isSecureCameraContext(): boolean {
    const host = window.location.hostname;
    return window.isSecureContext || host === 'localhost' || host === '127.0.0.1';
  }

  private async iniciar() {
    try {
      if (!this.isSecureCameraContext()) {
        this.setError('La cámara requiere HTTPS o localhost');
        return;
      }

      const video = this.videoEl.nativeElement;
      this.mensaje = 'Apunta al QR o código de barras';
      const session = await startBarcodeScanner(video, {
        deviceId: this.selectedDeviceId,
        onResult: result => this.resolveCode(result.text, result.format),
        onError: error => console.warn('[Scanner] decode error:', error),
      });
      if (this.closed) {
        session.stop();
        return;
      }
      this.controls = session;
      this.selectedDeviceId = this.controls.deviceId || this.selectedDeviceId;
      this.zoomValue = this.controls.zoomCurrent || this.controls.zoomMin || 1;
      this.cameras = await listScannerCameras();
      if (!this.closed) this.mensaje = this.controls.focusSupported
        ? `Listo (${this.controls.engine}). Toca la imagen si se ve borrosa`
        : `Listo (${this.controls.engine}). Mantén el código estable dentro del marco`;
    } catch (e: any) {
      this.detener();
      if (e?.name === 'NotAllowedError' || e?.name === 'PermissionDeniedError') this.setError('Permiso de cámara denegado');
      else if (e?.name === 'NotFoundError' || e?.name === 'DevicesNotFoundError') this.setError('No se encontró cámara');
      else if (e?.name === 'NotReadableError' || e?.name === 'TrackStartError') this.setError('Cámara en uso por otra app');
      else this.setError('Error al iniciar cámara');
    }
  }

  private resolveCode(raw: string, format = '') {
    const code = (raw || '').trim();
    if (!code || code.length < 3 || this.closed) return;

    const now = Date.now();
    if (code === this.lastCode && now - this.lastAt < 1200) return;
    this.lastCode = code;
    this.lastAt = now;
    this.closed = true;
    if (typeof navigator.vibrate === 'function') navigator.vibrate(35);
    this.mensaje = `${format || 'Código'} detectado`;
    this.detener();
    this.dialogRef.close(code);
  }

  private setError(message: string) {
    this.error = true;
    this.mensaje = message;
  }

  private detener() {
    try { this.controls?.stop(); } catch { /* ignore */ }
    this.controls = null;
    this.torchOn = false;
  }
}
