import { Directive, ElementRef, HostListener } from '@angular/core';

@Directive({
  selector: 'input[type="number"]',
  standalone: true,
})
export class AutoSelectDirective {
  constructor(private el: ElementRef<HTMLInputElement>) {}

  @HostListener('focus')
  onFocus() {
    const input = this.el.nativeElement;
    if (input.readOnly || input.disabled) return;
    try {
      input.select();
    } catch {}
  }
}