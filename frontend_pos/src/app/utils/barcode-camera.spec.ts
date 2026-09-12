import { optimizeScannerCamera, refocusScannerCamera, SCANNER_VIDEO_CONSTRAINTS } from './barcode-camera';

describe('barcode-camera', () => {
  function camera() {
    const track = {
      readyState: 'live',
      contentHint: '',
      getCapabilities: vi.fn(() => ({
        focusMode: ['continuous', 'single-shot'],
        exposureMode: ['continuous'],
        whiteBalanceMode: ['continuous'],
      })),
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
    expect(track.applyConstraints).toHaveBeenCalledWith({ advanced: [{
      focusMode: 'continuous',
      exposureMode: 'continuous',
      whiteBalanceMode: 'continuous',
    }] });
  });

  it('al tocar fuerza autofocus y vuelve al modo continuo', async () => {
    const { track, video } = camera();

    expect(await refocusScannerCamera(video)).toBe(true);

    expect(track.applyConstraints).toHaveBeenNthCalledWith(1, { advanced: [{ focusMode: 'single-shot' }] });
    expect(track.applyConstraints).toHaveBeenNthCalledWith(2, { advanced: [{ focusMode: 'continuous' }] });
  });
});
