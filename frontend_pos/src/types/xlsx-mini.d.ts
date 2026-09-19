declare module 'xlsx/dist/xlsx.mini.min.js' {
  import type * as XLSX from 'xlsx';
  const value: typeof XLSX;
  export default value;
}
