import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PosCategorySelectorComponent } from './pos-category-selector.component';
import { PosCategoryOption } from './pos-category.utils';

const categories: PosCategoryOption[] = [
  { id: 'pinturas', nombre: 'Pinturas', cantidad: 3, color: '#f59e0b' },
  { id: 'latex', nombre: 'Látex', padre_id: 'pinturas', cantidad: 2, color: '#f59e0b' },
  { id: 'plomeria', nombre: 'Plomería', cantidad: 1, color: '#3b82f6' },
  { id: 'vacia', nombre: 'Vacía', cantidad: 0 },
];

describe('PosCategorySelectorComponent', () => {
  beforeEach(async () => {
    localStorage.clear();
    await TestBed.configureTestingModule({ imports: [PosCategorySelectorComponent] }).compileComponents();
  });

  it('muestra accesos utilizables y oculta categorías vacías', () => {
    const fixture = TestBed.createComponent(PosCategorySelectorComponent);
    fixture.componentRef.setInput('categories', categories);
    fixture.detectChanges();
    const text = fixture.nativeElement.textContent;
    expect(text).toContain('Pinturas');
    expect(text).toContain('Plomería');
    expect(text).not.toContain('Vacía');
  });

  it('permite seleccionar una subcategoría desde el navegador', () => {
    const fixture = TestBed.createComponent(PosCategorySelectorComponent);
    fixture.componentRef.setInput('categories', categories);
    fixture.detectChanges();
    const emitted = vi.fn();
    fixture.componentInstance.selectedIdChange.subscribe(emitted);

    fixture.componentInstance.openPanel();
    fixture.detectChanges();
    const buttons = [...fixture.nativeElement.querySelectorAll('.children-list button')] as HTMLButtonElement[];
    const latex = buttons.find(button => button.textContent?.includes('Látex'));
    expect(latex).toBeTruthy();
    latex!.click();

    expect(emitted).toHaveBeenCalledWith('latex');
    expect(fixture.componentInstance.panelOpen).toBe(false);
  });

  it('conserva categorías fijadas por clave de usuario y sucursal', () => {
    const fixture = TestBed.createComponent(PosCategorySelectorComponent);
    fixture.componentRef.setInput('storageKey', 'user_branch');
    fixture.componentRef.setInput('categories', categories);
    fixture.detectChanges();
    fixture.componentInstance.togglePinned(new Event('click'), 'plomeria');

    expect(JSON.parse(localStorage.getItem('pos_category_pins_user_branch') || '[]')).toEqual(['plomeria']);
  });
});
