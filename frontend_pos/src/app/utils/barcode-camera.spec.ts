import {
  getScannerCameraCapabilities,
  optimizeScannerCamera,
  refocusScannerCamera,
  scannerVideoConstraints,
  SCANNER_FORMATS,
  SCANNER_VIDEO_CONSTRAINTS,
  setScannerTorch,
} from './barcode-camera';

describe('barcode-camera', () => {
  function camera() {
    const track = {
      readyState: 'live',
      contentHint: '',
      getCapabilities: vi.fn(() => ({
        focusMode: ['continuous', 'single-shot'],
        exposureMode: ['continuous'],
        whiteBalanceMode: ['continuous'],
        torch: true,
        zoom: { min: 1, max: 4 },
      })),
      getSettings: vi.fn(() => ({ deviceId: 'rear-camera', width: 1920, height: 1080, zoom: 1 })),
      applyConstraints: vi.fn(() => Promise.resolve()),
    };
    const video = {
      srcObject: { getVideoTracks: () => [track] },
      play: vi.fn(() => Promise.resolve()),
    } as unknown as HTMLVideoElement;
    return { track, video };
  }

  it('prefiere cámara trasera y resolución suficiente para barras pequeñas', () => {
    expect(SCANNER_VIDEO_CONSTRAINTS.video).toEqual(expect.objectContaining({
      facingMode: { ideal: 'environment' },
      width: { ideal: 1920 },
      height: { ideal: 1080 },
    }));
  });

  it('activa enfoque, exposición y balance de blancos continuos cuando existen', async () => {
    const { track, video } = camera();

    const supported = await optimizeScannerCamera(video);

    expect(supported).toBe(true);
    expect(track.contentHint).toBe('detail');
    expect(track.applyConstraints).toHaveBeenNthCalledWith(1, { advanced: [{ focusMode: 'continuous' }] });
    expect(track.applyConstraints).toHaveBeenNthCalledWith(2, { advanced: [{ exposureMode: 'continuous' }] });
    expect(track.applyConstraints).toHaveBeenNthCalledWith(3, { advanced: [{ whiteBalanceMode: 'continuous' }] });
  });

  it('al tocar fuerza autofocus y vuelve al modo continuo', async () => {
    const { track, video } = camera();

    expect(await refocusScannerCamera(video)).toBe(true);

    expect(track.applyConstraints).toHaveBeenNthCalledWith(1, { advanced: [{ focusMode: 'single-shot' }] });
    expect(track.applyConstraints).toHaveBeenNthCalledWith(2, { advanced: [{ focusMode: 'continuous' }] });
  });

  it('usa un perfil rápido limitado a QR y barras comerciales', () => {
    expect(SCANNER_FORMATS).toHaveLength(7);
  });

  it('permite seleccionar una cámara concreta sin forzar facingMode', () => {
    const constraints = scannerVideoConstraints('camera-2').video as MediaTrackConstraints;
    expect(constraints.deviceId).toEqual({ exact: 'camera-2' });
    expect(constraints.facingMode).toBeUndefined();
  });

  it('expone capacidades reales y activa la linterna cuando existe', async () => {
    const { track, video } = camera();
    expect(getScannerCameraCapabilities(video)).toEqual(expect.objectContaining({
      focusSupported: true,
      torchSupported: true,
      zoomSupported: true,
      deviceId: 'rear-camera',
      width: 1920,
      height: 1080,
    }));
    expect(await setScannerTorch(video, true)).toBe(true);
    expect(track.applyConstraints).toHaveBeenCalledWith({ advanced: [{ torch: true }] });
  });
});
