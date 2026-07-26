import { Component, ViewChild, ElementRef, AfterViewInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { BrowserMultiFormatReader } from '@zxing/browser';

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
      <div class="scanner-view">
        <video #video autoplay playsinline muted></video>
        <div class="scanner-frame"></div>
      </div>
      <div class="scanner-status" [class.success]="ultimoBarcode" [class.error]="errorMsg">
        @if (ultimoBarcode) {
          <span>Escaneado: {{ ultimoBarcode }}</span>
        } @else if (errorMsg) {
          <span>{{ errorMsg }}</span>
        } @else {
          <span>Esperando...</span>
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
      flex: 1; position: relative; overflow: hidden;
      video { width: 100%; height: 100%; object-fit: cover; }
    }
    .scanner-frame {
      position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%);
      width: min(72vw, 260px); height: min(72vw, 260px);
      border: 2px solid rgba(232,0,14,0.8); border-radius: 8px;
      box-shadow: 0 0 0 9999px rgba(0,0,0,0.4);
    }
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
        background: #E8000E; color: #fff; font-size: 0.9rem; cursor: pointer;
      }
    }
  `]
})
export class EscannerComponent implements AfterViewInit {
  @ViewChild('video') videoEl!: ElementRef<HTMLVideoElement>;

  private http = inject(HttpClient);
  private codeReader = new BrowserMultiFormatReader();
  private running = false;

  ultimoBarcode = '';
  errorMsg = '';

  ngAfterViewInit() {
    this.iniciar();
  }

  async iniciar() {
    if (this.running) return;
    this.errorMsg = '';
    this.ultimoBarcode = '';

    try {
      const devices = await BrowserMultiFormatReader.listVideoInputDevices();
      const back = devices.find((d: any) =>
        d.label.toLowerCase().includes('back') ||
        d.label.toLowerCase().includes('trasera') ||
        d.label.toLowerCase().includes('environment')
      );
      const deviceId = back?.deviceId || devices[0]?.deviceId;

      if (!deviceId) { this.errorMsg = 'No se encontró cámara'; return; }

      const video = this.videoEl.nativeElement;
      this.running = true;

      this.codeReader.decodeFromVideoDevice(deviceId, video, (result: any, err: any) => {
        if (result) {
          const barcode = result.getText();
          if (barcode && barcode.length >= 3) {
            this.ultimoBarcode = barcode;
            this.enviarBarcode(barcode);
            this.running = false;
            this.detenerVideo(video);
          }
        }
      });
    } catch (e: any) {
      if (e.name === 'NotAllowedError') this.errorMsg = 'Permiso de cámara denegado';
      else this.errorMsg = 'Error al iniciar cámara';
    }
  }

  private enviarBarcode(barcode: string) {
    this.http.post('/calculator/scanner/enviar', { barcode }).subscribe({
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

  reiniciar() {
    this.iniciar();
  }
}
