import { Injectable, signal, effect } from '@angular/core';

export type Theme = 'dark' | 'light';

@Injectable({
  providedIn: 'root'
})
export class ThemeService {
  private readonly STORAGE_KEY = 'ferreteria_union_theme';
  
  readonly theme = signal<Theme>(this.getInitialTheme());
  readonly isDark = signal<boolean>(this.theme() === 'dark');

  constructor() {
    effect(() => {
      const theme = this.theme();
      localStorage.setItem(this.STORAGE_KEY, theme);
      this.isDark.set(theme === 'dark');
      this.applyTheme(theme);
    });
  }

  private getInitialTheme(): Theme {
    const stored = localStorage.getItem(this.STORAGE_KEY) as Theme | null;
    if (stored) return stored;
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'dark';
  }

  private applyTheme(theme: Theme) {
    document.body.setAttribute('data-theme', theme);
    document.documentElement.style.setProperty(
      '--bg-primary', theme === 'dark' ? '#0F0F13' : '#F4F6FB'
    );
    document.documentElement.style.setProperty(
      '--bg-surface', theme === 'dark' ? '#1A1A24' : '#FFFFFF'
    );
  }

  toggle() {
    this.theme.update(t => t === 'dark' ? 'light' : 'dark');
  }
}
