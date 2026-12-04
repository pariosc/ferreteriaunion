import { CommonModule } from '@angular/common';
import { Component, EventEmitter, Input, OnChanges, Output, SimpleChanges } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';
import {
  POS_ALL_CATEGORIES,
  POS_UNCATEGORIZED,
  PosCategoryOption,
  posCategoryChildren,
  posCategoryPath,
  posCategoryRoot,
  posCategoryRoots,
  searchPosCategories,
} from './pos-category.utils';

@Component({
  selector: 'app-pos-category-selector',
  standalone: true,
  imports: [CommonModule, FormsModule, MatIconModule],
  templateUrl: './pos-category-selector.component.html',
  styleUrl: './pos-category-selector.component.scss',
})
export class PosCategorySelectorComponent implements OnChanges {
  @Input() categories: PosCategoryOption[] = [];
  @Input() selectedId = POS_ALL_CATEGORIES;
  @Input() uncategorizedCount = 0;
  @Input() storageKey = 'pos-categories';
  @Output() selectedIdChange = new EventEmitter<string>();

  panelOpen = false;
  query = '';
  previewRootId = '';
  pinnedIds: string[] = [];

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['storageKey']) this.loadPinned();
    const selectedRoot = posCategoryRoot(this.categories, this.selectedId);
    const roots = this.roots;
    if (selectedRoot?.cantidad) this.previewRootId = selectedRoot.id;
    else if (!roots.some(root => root.id === this.previewRootId)) this.previewRootId = roots[0]?.id || '';
    this.prunePinned();
  }

  get roots(): PosCategoryOption[] {
    return posCategoryRoots(this.categories);
  }

  get previewRoot(): PosCategoryOption | null {
    return this.roots.find(root => root.id === this.previewRootId) || null;
  }

  get children(): PosCategoryOption[] {
    return this.previewRootId ? posCategoryChildren(this.categories, this.previewRootId) : [];
  }

  get selectedPath(): string {
    return posCategoryPath(this.categories, this.selectedId);
  }

  get selectedCount(): number {
    if (this.selectedId === POS_ALL_CATEGORIES) {
      return this.roots.reduce((sum, root) => sum + root.cantidad, 0) + this.uncategorizedCount;
    }
    if (this.selectedId === POS_UNCATEGORIZED) return this.uncategorizedCount;
    return this.categories.find(category => category.id === this.selectedId)?.cantidad || 0;
  }

  get searchResults(): PosCategoryOption[] {
    return searchPosCategories(this.categories, this.query);
  }

  get quickCategories(): PosCategoryOption[] {
    const available = new Map(this.roots.map(root => [root.id, root]));
    const pinned = this.pinnedIds.map(id => available.get(id)).filter(Boolean) as PosCategoryOption[];
    // Las raíces ya vienen ordenadas por ventas reales; el conteo de catálogo
    // solo determina cuáles tienen productos disponibles para seleccionar.
    const fallback = pinned.length ? [] : this.roots.slice(0, 4);
    const selectedRoot = posCategoryRoot(this.categories, this.selectedId);
    const combined = [...pinned, ...fallback];
    if (selectedRoot?.cantidad && !combined.some(category => category.id === selectedRoot.id)) combined.push(selectedRoot);
    return combined.slice(0, 6);
  }

  openPanel(): void {
    const selectedRoot = posCategoryRoot(this.categories, this.selectedId);
    this.previewRootId = selectedRoot?.id || this.roots[0]?.id || '';
    this.query = '';
    this.panelOpen = true;
  }

  closePanel(): void {
    this.panelOpen = false;
    this.query = '';
  }

  select(categoryId: string): void {
    this.selectedIdChange.emit(categoryId);
    this.closePanel();
  }

  clearSelection(): void {
    this.selectedIdChange.emit(POS_ALL_CATEGORIES);
  }

  showRoot(rootId: string): void {
    this.previewRootId = rootId;
  }

  isPinned(rootId: string): boolean {
    return this.pinnedIds.includes(rootId);
  }

  isQuickActive(rootId: string): boolean {
    return posCategoryRoot(this.categories, this.selectedId)?.id === rootId;
  }

  togglePinned(event: Event, rootId: string): void {
    event.stopPropagation();
    this.pinnedIds = this.isPinned(rootId)
      ? this.pinnedIds.filter(id => id !== rootId)
      : [...this.pinnedIds, rootId].slice(-6);
    this.savePinned();
  }

  path(categoryId: string): string {
    return posCategoryPath(this.categories, categoryId);
  }

  trackCategory(_: number, category: PosCategoryOption): string {
    return category.id;
  }

  private loadPinned(): void {
    try {
      const saved = JSON.parse(localStorage.getItem(this.pinnedStorageKey()) || '[]');
      this.pinnedIds = Array.isArray(saved) ? saved.filter(id => typeof id === 'string').slice(0, 6) : [];
    } catch {
      this.pinnedIds = [];
    }
  }

  private savePinned(): void {
    try {
      localStorage.setItem(this.pinnedStorageKey(), JSON.stringify(this.pinnedIds));
    } catch { /* almacenamiento no disponible */ }
  }

  private prunePinned(): void {
    const valid = new Set(this.roots.map(root => root.id));
    const next = this.pinnedIds.filter(id => valid.has(id));
    if (next.length !== this.pinnedIds.length) {
      this.pinnedIds = next;
      this.savePinned();
    }
  }

  private pinnedStorageKey(): string {
    return `pos_category_pins_${this.storageKey}`;
  }

  protected readonly allId = POS_ALL_CATEGORIES;
  protected readonly uncategorizedId = POS_UNCATEGORIZED;
}
