import { Component, ViewChild, ElementRef, AfterViewInit, OnDestroy, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { createBarcodeReader, optimizeScannerCamera, refocusScannerCamera, SCANNER_VIDEO_CONSTRAINTS } from '../../utils/barcode-camera';

@Component({
  selector: 'app-escanner',
  standalone: true,
  imports: [CommonModule],
  template: `
    <div class="scanner-page">
      <div class="scanner-header">
        <h2>Escáner POS</h2>
        <p>Apunta al código de barras</p>
      </div>
      <div class="scanner-view" (click)="reenfocar()" title="Toca para reenfocar">
        <video #video autoplay playsinline muted></video>
        <div class="scanner-frame" [class.refocusing]="refocusing"><span></span></div>
        <div class="focus-tip">Toca para reenfocar</div>
      </div>
      <div class="scanner-status" [class.success]="ultimoBarcode" [class.error]="errorMsg">
        @if (ultimoBarcode) {
          <span>Escaneado: {{ ultimoBarcode }}</span>
        } @else if (errorMsg) {
          <span>{{ errorMsg }}</span>
        } @else {
          <span>{{ focusMessage }}</span>
        }
      </div>
      <div class="scanner-footer">
        <button (click)="reiniciar()">Reiniciar</button>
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
      button {
        padding: 10px 24px; border: none; border-radius: 8px;
        background: #FD7B41; color: #fff; font-size: 0.9rem; cursor: pointer;
      }
    }
    @keyframes scan-line { from { transform: translateY(-48px); } to { transform: translateY(48px); } }
    @keyframes focus-pulse { 50% { transform: translate(-50%, -50%) scale(.94); box-shadow: 0 0 0 9999px rgba(0,0,0,.4), 0 0 26px rgba(255,255,255,.65); } }
  `]
})
export class EscannerComponent implements AfterViewInit, OnDestroy {
  @ViewChild('video') videoEl!: ElementRef<HTMLVideoElement>;

  private http = inject(HttpClient);
  private codeReader = createBarcodeReader();
  private controls: any = null;
  private running = false;

  ultimoBarcode = '';
  errorMsg = '';
  focusMessage = 'Preparando enfoque…';
  refocusing = false;

  ngAfterViewInit() {
    this.iniciar();
  }

  ngOnDestroy() {
    this.detener();
  }

  async iniciar() {
    if (this.running) return;
    this.errorMsg = '';
    this.ultimoBarcode = '';

    try {
      const video = this.videoEl.nativeElement;
      this.running = true;

      this.controls = await (this.codeReader as any).decodeFromConstraints(SCANNER_VIDEO_CONSTRAINTS, video, (result: any, err: any) => {
        if (result) {
          const barcode = result.getText();
          if (barcode && barcode.length >= 3) {
            this.ultimoBarcode = barcode;
            this.enviarBarcode(barcode);
            this.running = false;
            this.detener();
          }
        }
      });
      const focusSupported = await optimizeScannerCamera(video);
      this.focusMessage = focusSupported
        ? 'Enfoque continuo activo · toca si se ve borroso'
        : 'Apunta al QR o código de barras';
    } catch (e: any) {
      this.detener();
      if (e.name === 'NotAllowedError') this.errorMsg = 'Permiso de cámara denegado';
      else this.errorMsg = 'Error al iniciar cámara';
    }
  }

  private enviarBarcode(barcode: string) {
    this.http.post('/scanner/enviar', { barcode }).subscribe({
      error: () => this.errorMsg = 'Error al enviar',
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
    try { this.controls?.stop?.(); } catch { /* ignore */ }
    this.controls = null;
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

  reiniciar() {
    this.detener();
    this.iniciar();
  }
}
