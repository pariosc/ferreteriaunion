import { Injectable, NgZone } from '@angular/core';
import { Subscription } from 'rxjs';

export interface ScannerWedgeOptions {
  /** Llamado con el código decodificado (ya trimmeado). */
  onScan: (code: string) => void;
  /** Largo mínimo del código para considerarlo un escaneo. Default 3. */
  minLength?: number;
  /**
   * Máximo de milisegundos entre teclas para considerarlas parte de la misma
   * ráfaga de la pistola. Un humano tecleando es más lento y nunca dispara.
   * Default 55.
   */
  maxInterKeyMs?: number;
  /**
   * Si el foco está en un input/textarea/select/contenteditable, no capturar
   * (se asume tecleo manual). Default true. Ponelo en false solo si el campo
   * de búsqueda NO debe recibir el texto de la pistola.
   */
  ignoreWhenTypingInField?: boolean;
  /** Gate opcional: si devuelve false, se ignoran los escaneos. */
  enabled?: () => boolean;
}

/**
 * Escucha global de "pistola" lectora de códigos de barras (HID keyboard-wedge).
 * La pistola emite las teclas del código muy rápido y normalmente termina con
 * Enter; algunas no mandan Enter, así que también se vuelca el buffer tras una
 * pausa corta. Uso:
 *
 *   const sub = scanner.register({ onScan: code => this.buscarYAgregar(code) });
 *   // ngOnDestroy
 *   sub.unsubscribe();
 */
@Injectable({ providedIn: 'root' })
export class ScannerWedgeService {
  constructor(private zone: NgZone) {}

  register(options: ScannerWedgeOptions): Subscription {
    const minLength = options.minLength ?? 3;
    const maxInterKeyMs = options.maxInterKeyMs ?? 55;
    const ignoreWhenTypingInField = options.ignoreWhenTypingInField ?? true;
    const idleFlushMs = 120;

    let buf = '';
    let lastTs = 0;
    let idleTimer: ReturnType<typeof setTimeout> | null = null;

    const reset = () => {
      buf = '';
      lastTs = 0;
      if (idleTimer) { clearTimeout(idleTimer); idleTimer = null; }
    };

    const emit = (code: string) => {
      reset();
      const clean = (code || '').trim();
      if (clean.length < minLength) return;
      // Volver a la zona de Angular para que la vista se actualice.
      this.zone.run(() => options.onScan(clean));
    };

    const inTextField = (): boolean => {
      const el = document.activeElement as HTMLElement | null;
      if (!el) return false;
      const tag = (el.tagName || '').toUpperCase();
      return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
    };

    const onKey = (e: KeyboardEvent) => {
      if (options.enabled && !options.enabled()) return;
      if (ignoreWhenTypingInField && inTextField()) { reset(); return; }
      if (e.ctrlKey || e.metaKey || e.altKey) return;

      const now = performance.now();
      const gap = now - lastTs;

      if (e.key === 'Enter') {
        if (buf.length >= minLength) {
          e.preventDefault();
          e.stopImmediatePropagation();
          emit(buf);
        } else {
          reset();
        }
        return;
      }

      // Solo caracteres imprimibles de una tecla.
      if (!e.key || e.key.length !== 1) return;

      if (buf.length === 0 || gap <= maxInterKeyMs) {
        buf += e.key;
        lastTs = now;
        // Evitar que el caracter dispare atajos globales mientras se arma la ráfaga.
        if (buf.length > 1) {
          e.preventDefault();
          e.stopImmediatePropagation();
        }
      } else {
        // Pausa demasiado larga: era tecleo humano, reiniciar con esta tecla.
        buf = e.key;
        lastTs = now;
      }

      // Fallback para pistolas sin sufijo Enter: volcar tras una pausa corta.
      if (idleTimer) clearTimeout(idleTimer);
      idleTimer = setTimeout(() => {
        if (buf.length >= minLength) emit(buf);
        else reset();
      }, idleFlushMs);
    };

    // Fuera de la zona de Angular para no disparar CD en cada tecla.
    this.zone.runOutsideAngular(() => {
      window.addEventListener('keydown', onKey, true);
    });

    const sub = new Subscription();
    sub.add(() => {
      window.removeEventListener('keydown', onKey, true);
      reset();
    });
    return sub;
  }
}
