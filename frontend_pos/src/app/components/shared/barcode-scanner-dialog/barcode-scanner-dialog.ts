import { AfterViewInit, Component, ElementRef, OnDestroy, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatDialogRef } from '@angular/material/dialog';
import { BrowserMultiFormatReader } from '@zxing/browser';
import { BarcodeFormat, DecodeHintType } from '@zxing/library';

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
        <button type="button" mat-icon-button (click)="cerrar()" aria-label="Cerrar">
          <mat-icon>close</mat-icon>
        </button>
      </div>

      <div class="scanner-view">
        <video #video autoplay playsinline muted></video>
        <div class="scanner-frame"></div>
      </div>

      <div class="scanner-status" [class.error]="error">
        <mat-icon>{{ error ? 'error_outline' : 'qr_code_scanner' }}</mat-icon>
        <span>{{ mensaje }}</span>
      </div>
    </div>
  `,
  styles: [`
    .scanner-dialog { width: min(94vw, 460px); background: #050505; color: white; overflow: hidden; }
    .scanner-head { min-height: 54px; padding: 10px 12px; display: flex; align-items: center; justify-content: space-between; background: #111827; }
    .scanner-head strong { display: block; font-size: 0.98rem; }
    .scanner-head span { display: block; color: #9ca3af; font-size: 0.78rem; margin-top: 2px; }
    .scanner-head button { color: white; }
    .scanner-view { position: relative; height: min(70vh, 420px); min-height: 280px; background: #000; overflow: hidden; }
    video { width: 100%; height: 100%; object-fit: cover; }
    .scanner-frame { position: absolute; top: 50%; left: 50%; width: min(68vw, 250px); height: min(68vw, 250px); transform: translate(-50%, -50%); border: 2px solid rgba(253, 123, 65, 0.12); border-radius: 12px; box-shadow: 0 0 0 9999px rgba(0,0,0,0.35); }
    .scanner-status { min-height: 44px; padding: 10px 12px; display: flex; align-items: center; justify-content: center; gap: 8px; background: #111; color: #d1d5db; font-size: 0.84rem; font-weight: 700; }
    .scanner-status mat-icon { color: #22c55e; font-size: 19px; width: 19px; height: 19px; }
    .scanner-status.error { color: #fecaca; background: #3f0b0b; }
    .scanner-status.error mat-icon { color: #f87171; }
  `]
})
export class BarcodeScannerDialog implements AfterViewInit, OnDestroy {
  @ViewChild('video') videoEl!: ElementRef<HTMLVideoElement>;

  mensaje = 'Solicitando permiso de cámara...';
  error = false;

  private controls: any = null;
  private detectorTimer: ReturnType<typeof setInterval> | null = null;
  private closed = false;
  private lastCode = '';
  private lastAt = 0;
  private formats = [
    BarcodeFormat.QR_CODE,
    BarcodeFormat.EAN_13,
    BarcodeFormat.EAN_8,
    BarcodeFormat.UPC_A,
    BarcodeFormat.UPC_E,
    BarcodeFormat.CODE_128,
    BarcodeFormat.CODE_39,
    BarcodeFormat.CODE_93,
    BarcodeFormat.ITF,
    BarcodeFormat.CODABAR,
    BarcodeFormat.DATA_MATRIX,
    BarcodeFormat.PDF_417,
  ];
  private reader = new BrowserMultiFormatReader(new Map<DecodeHintType, any>([
    [DecodeHintType.POSSIBLE_FORMATS, this.formats],
    [DecodeHintType.TRY_HARDER, true],
  ]), {
    delayBetweenScanAttempts: 120,
    delayBetweenScanSuccess: 700,
    tryPlayVideoTimeout: 5000,
  });

  constructor(private dialogRef: MatDialogRef<BarcodeScannerDialog, string>) {}

  ngAfterViewInit() {
    this.iniciar();
  }

  ngOnDestroy() {
    this.detener();
  }

  cerrar() {
    this.dialogRef.close();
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
      this.startNativeDetector(video);

      this.controls = await (this.reader as any).decodeFromConstraints({
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
      }, video, (result: any, err: any) => {
        if (err) {
          const name = err?.name || '';
          if (name && name !== 'NotFoundException' && name !== 'ChecksumException' && name !== 'FormatException') {
            console.warn('[Scanner] decode error:', err?.message || err);
          }
          return;
        }
        if (result) this.resolveCode(result.getText());
      });
    } catch (e: any) {
      if (e?.name === 'NotAllowedError' || e?.name === 'PermissionDeniedError') this.setError('Permiso de cámara denegado');
      else if (e?.name === 'NotFoundError' || e?.name === 'DevicesNotFoundError') this.setError('No se encontró cámara');
      else if (e?.name === 'NotReadableError' || e?.name === 'TrackStartError') this.setError('Cámara en uso por otra app');
      else this.setError('Error al iniciar cámara');
    }
  }

  private resolveCode(raw: string) {
    const code = (raw || '').trim();
    if (!code || code.length < 3 || this.closed) return;

    const now = Date.now();
    if (code === this.lastCode && now - this.lastAt < 1200) return;
    this.lastCode = code;
    this.lastAt = now;
    this.closed = true;
    this.dialogRef.close(code);
  }

  private startNativeDetector(video: HTMLVideoElement) {
    const BarcodeDetectorCtor = (window as any).BarcodeDetector;
    if (!BarcodeDetectorCtor) return;

    let detector: any;
    try {
      detector = new BarcodeDetectorCtor({
        formats: ['qr_code', 'ean_13', 'ean_8', 'upc_a', 'upc_e', 'code_128', 'code_39', 'code_93', 'itf', 'codabar', 'data_matrix', 'pdf417'],
      });
    } catch {
      detector = new BarcodeDetectorCtor();
    }

    this.detectorTimer = setInterval(async () => {
      if (this.closed || video.readyState < 2) return;
      try {
        const results = await detector.detect(video);
        const value = results?.[0]?.rawValue || results?.[0]?.rawValueText;
        if (value) this.resolveCode(value);
      } catch {
        // El detector nativo puede fallar hasta tener frames utilizables.
      }
    }, 250);
  }

  private setError(message: string) {
    this.error = true;
    this.mensaje = message;
  }

  private detener() {
    try { this.controls?.stop?.(); } catch { /* ignore */ }
    this.controls = null;
    if (this.detectorTimer) clearInterval(this.detectorTimer);
    this.detectorTimer = null;
    const video = this.videoEl?.nativeElement;
    const stream = video?.srcObject as MediaStream | null;
    stream?.getTracks().forEach(track => track.stop());
    if (video) video.srcObject = null;
  }
}
