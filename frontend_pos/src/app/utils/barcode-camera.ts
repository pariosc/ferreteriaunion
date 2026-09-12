import { BrowserMultiFormatReader } from '@zxing/browser';
import { BarcodeFormat, DecodeHintType } from '@zxing/library';

export const SCANNER_FORMATS = [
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

export const SCANNER_NATIVE_FORMATS = [
  'qr_code', 'ean_13', 'ean_8', 'upc_a', 'upc_e', 'code_128',
  'code_39', 'code_93', 'itf', 'codabar', 'data_matrix', 'pdf417',
];

export const SCANNER_VIDEO_CONSTRAINTS: MediaStreamConstraints = {
  audio: false,
  video: {
    facingMode: { ideal: 'environment' },
    width: { ideal: 1920 },
    height: { ideal: 1080 },
    frameRate: { ideal: 30 },
    aspectRatio: { ideal: 16 / 9 },
  },
};

export function createBarcodeReader(): BrowserMultiFormatReader {
  return new BrowserMultiFormatReader(new Map<DecodeHintType, unknown>([
    [DecodeHintType.POSSIBLE_FORMATS, SCANNER_FORMATS],
    [DecodeHintType.TRY_HARDER, true],
  ]), {
    delayBetweenScanAttempts: 90,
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

/** Solicita calidad de detalle y los modos automáticos soportados por la cámara. */
export async function optimizeScannerCamera(video: HTMLVideoElement): Promise<boolean> {
  const track = videoTrack(video);
  if (!track) return false;
  try { track.contentHint = 'detail'; } catch { /* Safari antiguo */ }

  const capabilities = (track.getCapabilities?.() || {}) as Record<string, any>;
  const continuous: Record<string, unknown> = {};
  if (capabilities['focusMode']?.includes?.('continuous')) continuous['focusMode'] = 'continuous';
  if (capabilities['exposureMode']?.includes?.('continuous')) continuous['exposureMode'] = 'continuous';
  if (capabilities['whiteBalanceMode']?.includes?.('continuous')) continuous['whiteBalanceMode'] = 'continuous';
  await applyAdvanced(track, continuous);
  return Boolean(capabilities['focusMode']?.includes?.('continuous') || capabilities['focusMode']?.includes?.('single-shot'));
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
