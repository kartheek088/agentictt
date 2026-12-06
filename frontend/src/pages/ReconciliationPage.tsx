import React, { useEffect, useState } from 'react';
import { FileSpreadsheet, Upload } from 'lucide-react';
import { api } from '../services/api';
import type { DataDiscrepancy } from '../types';

const BADGE_MAP: Record<string, string> = {
  Verified: 'bg-emerald-950/50 text-emerald-300 border-emerald-700/50',
  'Conflicting information': 'bg-rose-950/50 text-rose-300 border-rose-700/50',
  'Missing information': 'bg-amber-950/50 text-amber-300 border-amber-700/50',
  'Configurable assumption': 'bg-indigo-950/50 text-indigo-300 border-indigo-700/50',
  'Requires confirmation': 'bg-sky-950/50 text-sky-300 border-sky-700/50',
};

export const ReconciliationPage: React.FC = () => {
  const [items, setItems] = useState<DataDiscrepancy[]>([]);
  const [preview, setPreview] = useState<{
    source_file: string;
    odd_count: number;
    even_count: number;
    odd_rows: Record<string, unknown>[];
  } | null>(null);
  const [showPreview, setShowPreview] = useState(false);
  const [uploadErr, setUploadErr] = useState<string | null>(null);

  useEffect(() => {
    api.listDiscrepancies().then(setItems);
  }, []);

  const handleLoadBuiltIn = async () => {
    setUploadErr(null);
    const res = await api.getReferenceWorkloadPreview();
    setPreview(res);
    setShowPreview(true);
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadErr(null);
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let binary = '';
      for (let i = 0; i < bytes.length; i++) {
        binary += String.fromCharCode(bytes[i]);
      }
      const b64 = btoa(binary);
      const res = await api.parseUploadedWorkload(file.name, b64);
      setPreview(res);
      setShowPreview(true);
    } catch (err) {
      setUploadErr(err instanceof Error ? err.message : 'Failed to parse Excel file');
    }
  };

  return (
    <div className="p-6 space-y-5 max-w-6xl mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">
            Reference Data Reconciliation & Assumptions
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Discrepancies between ODD SEM 26-27 WORKLOAD.xlsx and the supplied timetable PDFs, plus explicit demonstration assumptions
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <button
            onClick={handleLoadBuiltIn}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-slate-200 hover:bg-slate-800"
          >
            <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-400" />
            Inspect Reference Excel
          </button>
          <label className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500 cursor-pointer">
            <Upload className="h-3.5 w-3.5" />
            <span>Parse .xlsx File</span>
            <input type="file" accept=".xlsx" onChange={handleFileUpload} className="hidden" />
          </label>
        </div>
      </div>

      {uploadErr && (
        <div className="rounded-md border border-rose-800/60 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
          {uploadErr}
        </div>
      )}

      {showPreview && preview && (
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <div className="font-semibold text-slate-200">
              Parsed Excel Workload: {preview.source_file} ({preview.odd_count} Odd Sem rows, {preview.even_count} Even Sem rows)
            </div>
            <button
              onClick={() => setShowPreview(false)}
              className="text-slate-400 hover:text-slate-200"
            >
              Hide
            </button>
          </div>
          <div className="max-h-60 overflow-y-auto rounded border border-slate-800">
            <table className="w-full text-left text-[11px]">
              <thead className="bg-slate-950 text-slate-400 sticky top-0">
                <tr>
                  <th className="px-3 py-1.5">Faculty</th>
                  <th className="px-3 py-1.5">Code</th>
                  <th className="px-3 py-1.5">Subject</th>
                  <th className="px-3 py-1.5">Sem / Dept</th>
                  <th className="px-3 py-1.5">Expr → Hours</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {preview.odd_rows.map((r, i) => (
                  <tr key={i} className="hover:bg-slate-900/40">
                    <td className="px-3 py-1.5 text-slate-200">{String(r.faculty_raw || '')}</td>
                    <td className="px-3 py-1.5 font-mono text-slate-300">{String(r.subject_code || '—')}</td>
                    <td className="px-3 py-1.5 text-slate-300">{String(r.subject_name || '')}</td>
                    <td className="px-3 py-1.5 text-slate-400">
                      {String(r.semester || '')} {String(r.department || '')}
                    </td>
                    <td className="px-3 py-1.5 text-indigo-300">
                      {String(r.workload_raw || '')} → {String(r.workload_hours || 0)}h ({String(r.workload_interpretation || '')})
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-hidden">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
            <tr>
              <th className="px-4 py-2.5">Category</th>
              <th className="px-4 py-2.5">Classification</th>
              <th className="px-4 py-2.5">Source Value</th>
              <th className="px-4 py-2.5">Normalized / Assumption</th>
              <th className="px-4 py-2.5">Notes</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {items.map((d) => (
              <tr key={d.id} className="hover:bg-slate-900/40 align-top">
                <td className="px-4 py-2.5 font-medium text-slate-200">
                  <div>{d.category}</div>
                  <div className="text-[11px] text-slate-500">{d.entity_ref}</div>
                </td>
                <td className="px-4 py-2.5">
                  <span
                    className={`inline-block rounded border px-2 py-0.5 text-[10px] ${
                      BADGE_MAP[d.classification] || 'bg-slate-800 text-slate-300 border-slate-700'
                    }`}
                  >
                    {d.classification}
                  </span>
                </td>
                <td className="px-4 py-2.5 text-slate-300 max-w-xs">{d.source_value}</td>
                <td className="px-4 py-2.5 text-slate-200 max-w-xs">{d.normalized_value}</td>
                <td className="px-4 py-2.5 text-slate-400 max-w-xs">{d.notes}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
