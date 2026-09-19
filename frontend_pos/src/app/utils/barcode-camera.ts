import { BrowserMultiFormatReader, IScannerControls } from '@zxing/browser';
import { BarcodeFormat, DecodeHintType } from '@zxing/library';

export const SCANNER_FORMATS = [
  BarcodeFormat.QR_CODE,
  BarcodeFormat.EAN_13,
  BarcodeFormat.EAN_8,
  BarcodeFormat.UPC_A,
  BarcodeFormat.UPC_E,
  BarcodeFormat.CODE_128,
  BarcodeFormat.CODE_39,
];

export const SCANNER_EXTENDED_FORMATS = [
  ...SCANNER_FORMATS,
  BarcodeFormat.CODE_93,
  BarcodeFormat.ITF,
  BarcodeFormat.CODABAR,
  BarcodeFormat.DATA_MATRIX,
  BarcodeFormat.PDF_417,
];

export const SCANNER_NATIVE_FORMATS = [
  'qr_code', 'ean_13', 'ean_8', 'upc_a', 'upc_e', 'code_128', 'code_39',
];

export const SCANNER_VIDEO_CONSTRAINTS: MediaStreamConstraints = {
  audio: false,
  video: {
    facingMode: { ideal: 'environment' },
    width: { ideal: 1920 },
    height: { ideal: 1080 },
    frameRate: { ideal: 30, max: 30 },
    aspectRatio: { ideal: 16 / 9 },
  },
};

export interface BarcodeScanResult {
  text: string;
  format: string;
  engine: 'native' | 'zxing';
}

export interface ScannerCameraCapabilities {
  focusSupported: boolean;
  torchSupported: boolean;
  zoomSupported: boolean;
  zoomMin?: number;
  zoomMax?: number;
  zoomCurrent?: number;
  deviceId?: string;
  width?: number;
  height?: number;
}

export interface BarcodeScannerSession extends ScannerCameraCapabilities {
  engine: 'native' | 'zxing';
  stop: () => void;
  setTorch: (enabled: boolean) => Promise<boolean>;
  setZoom: (value: number) => Promise<boolean>;
}

export interface BarcodeScannerOptions {
  deviceId?: string;
  extendedFormats?: boolean;
  tryHarder?: boolean;
  onResult: (result: BarcodeScanResult) => void;
  onError?: (error: unknown) => void;
}

interface NativeBarcodeDetector {
  detect(source: HTMLVideoElement): Promise<Array<{ rawValue?: string; rawValueText?: string; format?: string }>>;
}

interface NativeBarcodeDetectorConstructor {
  new(options?: { formats?: string[] }): NativeBarcodeDetector;
  getSupportedFormats?: () => Promise<string[]>;
}

export function scannerVideoConstraints(deviceId?: string): MediaStreamConstraints {
  const video = { ...(SCANNER_VIDEO_CONSTRAINTS.video as MediaTrackConstraints) };
  if (deviceId) {
    delete video.facingMode;
    video.deviceId = { exact: deviceId };
  }
  return { audio: false, video };
}

export function createBarcodeReader(extendedFormats = false, tryHarder = false): BrowserMultiFormatReader {
  return new BrowserMultiFormatReader(new Map<DecodeHintType, unknown>([
    [DecodeHintType.POSSIBLE_FORMATS, extendedFormats ? SCANNER_EXTENDED_FORMATS : SCANNER_FORMATS],
    [DecodeHintType.TRY_HARDER, tryHarder],
  ]), {
    delayBetweenScanAttempts: 110,
    delayBetweenScanSuccess: 650,
    tryPlayVideoTimeout: 6000,
  });
}

function videoTrack(video: HTMLVideoElement): MediaStreamTrack | null {
  const stream = video.srcObject as MediaStream | null;
  return stream?.getVideoTracks?.()[0] || null;
}

async function applyAdvanced(track: MediaStreamTrack, values: Record<string, unknown>): Promise<boolean> {
  if (!Object.keys(values).length || !track.applyConstraints) return false;
  try {
    await track.applyConstraints({ advanced: [values as MediaTrackConstraintSet] });
    return true;
  } catch {
    return false;
  }
}

export function getScannerCameraCapabilities(video: HTMLVideoElement): ScannerCameraCapabilities {
  const track = videoTrack(video);
  if (!track) return { focusSupported: false, torchSupported: false, zoomSupported: false };
  const capabilities = (track.getCapabilities?.() || {}) as Record<string, any>;
  const settings = (track.getSettings?.() || {}) as Record<string, any>;
  const focusModes: string[] = capabilities['focusMode'] || [];
  return {
    focusSupported: focusModes.includes('continuous') || focusModes.includes('single-shot'),
    torchSupported: capabilities['torch'] === true,
    zoomSupported: Number.isFinite(capabilities['zoom']?.min) && Number.isFinite(capabilities['zoom']?.max),
    zoomMin: capabilities['zoom']?.min,
    zoomMax: capabilities['zoom']?.max,
    zoomCurrent: settings['zoom'],
    deviceId: settings['deviceId'],
    width: settings['width'],
    height: settings['height'],
  };
}

/** Solicita calidad de detalle y aplica cada automatismo por separado. */
export async function optimizeScannerCamera(video: HTMLVideoElement): Promise<boolean> {
  const track = videoTrack(video);
  if (!track) return false;
  try { track.contentHint = 'detail'; } catch { /* Safari antiguo */ }

  const capabilities = (track.getCapabilities?.() || {}) as Record<string, any>;
  if (capabilities['focusMode']?.includes?.('continuous')) await applyAdvanced(track, { focusMode: 'continuous' });
  if (capabilities['exposureMode']?.includes?.('continuous')) await applyAdvanced(track, { exposureMode: 'continuous' });
  if (capabilities['whiteBalanceMode']?.includes?.('continuous')) await applyAdvanced(track, { whiteBalanceMode: 'continuous' });
  return getScannerCameraCapabilities(video).focusSupported;
}

/** Fuerza un nuevo ciclo de autofocus al tocar la vista, si el dispositivo lo permite. */
export async function refocusScannerCamera(video: HTMLVideoElement): Promise<boolean> {
  const track = videoTrack(video);
  if (!track || track.readyState !== 'live') return false;
  const capabilities = (track.getCapabilities?.() || {}) as Record<string, any>;
  const modes: string[] = capabilities['focusMode'] || [];
  if (modes.includes('single-shot')) {
    const focused = await applyAdvanced(track, { focusMode: 'single-shot' });
    if (focused && modes.includes('continuous')) {
      await new Promise(resolve => setTimeout(resolve, 220));
      await applyAdvanced(track, { focusMode: 'continuous' });
    }
    return focused;
  }
  if (modes.includes('continuous')) return applyAdvanced(track, { focusMode: 'continuous' });
  try {
    await video.play();
    return true;
  } catch {
    return false;
  }
}

export async function setScannerTorch(video: HTMLVideoElement, enabled: boolean): Promise<boolean> {
  const track = videoTrack(video);
  if (!track || getScannerCameraCapabilities(video).torchSupported !== true) return false;
  return applyAdvanced(track, { torch: enabled });
}

export async function setScannerZoom(video: HTMLVideoElement, value: number): Promise<boolean> {
  const track = videoTrack(video);
  const caps = getScannerCameraCapabilities(video);
  if (!track || !caps.zoomSupported || caps.zoomMin == null || caps.zoomMax == null) return false;
  const normalized = Math.min(caps.zoomMax, Math.max(caps.zoomMin, value));
  return applyAdvanced(track, { zoom: normalized });
}

export async function listScannerCameras(): Promise<MediaDeviceInfo[]> {
  if (!navigator.mediaDevices?.enumerateDevices) return [];
  const devices = await navigator.mediaDevices.enumerateDevices();
  return devices.filter(device => device.kind === 'videoinput');
}

function stopStream(video: HTMLVideoElement, stream: MediaStream, zxing?: IScannerControls | null) {
  try { zxing?.stop(); } catch { /* ignore */ }
  stream.getTracks().forEach(track => track.stop());
  if (video.srcObject === stream) video.srcObject = null;
}

async function supportedNativeDetector(formats: string[]): Promise<NativeBarcodeDetectorConstructor | null> {
  const ctor = (globalThis as any).BarcodeDetector as NativeBarcodeDetectorConstructor | undefined;
  if (!ctor?.getSupportedFormats) return null;
  try {
    const supported = await ctor.getSupportedFormats();
    if (!formats.every(format => supported.includes(format))) return null;
    return ctor;
  } catch {
    return null;
  }
}

/** Abre una cámara y elige un único decodificador para no procesar cada frame dos veces. */
export async function startBarcodeScanner(
  video: HTMLVideoElement,
  options: BarcodeScannerOptions,
): Promise<BarcodeScannerSession> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new DOMException('El navegador no ofrece acceso a cámara', 'NotSupportedError');
  }

  const stream = await navigator.mediaDevices.getUserMedia(scannerVideoConstraints(options.deviceId));
  let stopped = false;
  let nativeTimer: ReturnType<typeof setTimeout> | null = null;
  let zxingControls: IScannerControls | null = null;
  video.srcObject = stream;

  try {
    await video.play();
    await optimizeScannerCamera(video);
    const caps = getScannerCameraCapabilities(video);
    const nativeFormats = options.extendedFormats ? [] : SCANNER_NATIVE_FORMATS;
    const NativeDetector = nativeFormats.length ? await supportedNativeDetector(nativeFormats) : null;

    const stop = () => {
      if (stopped) return;
      stopped = true;
      if (nativeTimer) clearTimeout(nativeTimer);
      nativeTimer = null;
      stopStream(video, stream, zxingControls);
    };
    const setTorch = (enabled: boolean) => setScannerTorch(video, enabled);
    const setZoom = (value: number) => setScannerZoom(video, value);

    if (NativeDetector) {
      const detector = new NativeDetector({ formats: nativeFormats });
      let nativeErrorReported = false;
      const detectFrame = async () => {
        if (stopped) return;
        if (!document.hidden && video.readyState >= 2) {
          try {
            const results = await detector.detect(video);
            if (!stopped && results?.[0]) {
              const first = results[0];
              const text = (first.rawValue || first.rawValueText || '').trim();
              if (text) options.onResult({ text, format: first.format || 'desconocido', engine: 'native' });
            }
          } catch (error) {
            if (!stopped && !nativeErrorReported) {
              nativeErrorReported = true;
              options.onError?.(error);
            }
          }
        }
        if (!stopped) nativeTimer = setTimeout(detectFrame, 140);
      };
      nativeTimer = setTimeout(detectFrame, 0);
      return { ...caps, engine: 'native', stop, setTorch, setZoom };
    }

    const reader = createBarcodeReader(Boolean(options.extendedFormats), Boolean(options.tryHarder));
    zxingControls = await reader.decodeFromStream(stream, video, (result, error) => {
      if (stopped) return;
      if (result) {
        options.onResult({
          text: result.getText().trim(),
          format: BarcodeFormat[result.getBarcodeFormat()] || 'desconocido',
          engine: 'zxing',
        });
        return;
      }
      const name = (error as any)?.name || '';
      if (error && name !== 'NotFoundException' && name !== 'ChecksumException' && name !== 'FormatException') {
        options.onError?.(error);
      }
    });
    return { ...caps, engine: 'zxing', stop, setTorch, setZoom };
  } catch (error) {
    stopStream(video, stream, zxingControls);
    throw error;
  }
}
