import React, { useState, useEffect } from 'react';
import clsx from 'clsx';
import { Database, Plus, RefreshCw, Save, X, Edit2, Check } from 'lucide-react';
import { api } from '../../../services/api';

const DOMAIN_SCHEMAS: Record<string, { label: string, columns: { key: string, label: string, type?: string, isPk?: boolean }[] }> = {
  locations: {
    label: 'Locations',
    columns: [
      { key: 'location_id', label: 'Location ID', isPk: true },
      { key: 'name', label: 'Name' },
      { key: 'address', label: 'Address' },
      { key: 'region', label: 'Region' }
    ]
  },
  equipment: {
    label: 'Equipment',
    columns: [
      { key: 'equipment_id', label: 'Equipment ID', isPk: true },
      { key: 'equipment_name', label: 'Name' },
      { key: 'equipment_type', label: 'Type' },
      { key: 'manufacturer', label: 'Manufacturer' },
      { key: 'model', label: 'Model' },
      { key: 'voltage_rating', label: 'Voltage Rating' },
      { key: 'location_id', label: 'Location ID' },
      { key: 'install_date', label: 'Install Date', type: 'date' }
    ]
  },
  procedure_templates: {
    label: 'Procedure Templates',
    columns: [
      { key: 'procedure_id', label: 'Proc ID', isPk: true },
      { key: 'title', label: 'Title' },
      { key: 'work_type', label: 'Work Type' },
      { key: 'equipment_type', label: 'Equipment Type' },
      { key: 'applies_to_location_id', label: 'Location ID' },
      { key: 'version', label: 'Version', type: 'number' },
      { key: 'description', label: 'Description' }
    ]
  },
  procedure_steps: {
    label: 'Procedure Steps',
    columns: [
      { key: 'procedure_id', label: 'Proc ID', isPk: true },
      { key: 'step_number', label: 'Step #', type: 'number', isPk: true },
      { key: 'step_desc', label: 'Description' },
      { key: 'acceptance_criteria', label: 'Acceptance Criteria' }
    ]
  },
  procedure_tools: {
    label: 'Procedure Tools',
    columns: [
      { key: 'procedure_id', label: 'Proc ID', isPk: true },
      { key: 'tool_name', label: 'Tool Name', isPk: true },
      { key: 'quantity', label: 'Quantity', type: 'number' }
    ]
  },
  procedure_ppe: {
    label: 'Procedure PPE',
    columns: [
      { key: 'procedure_id', label: 'Proc ID', isPk: true },
      { key: 'ppe_item', label: 'PPE Item', isPk: true }
    ]
  },
  inventory: {
    label: 'Inventory',
    columns: [
      { key: 'item_id', label: 'Item ID', isPk: true },
      { key: 'item_name', label: 'Item Name' },
      { key: 'category', label: 'Category' },
      { key: 'unit', label: 'Unit' },
      { key: 'qty_in_stock', label: 'Qty In Stock', type: 'number' },
      { key: 'min_stock_level', label: 'Min Stock Level', type: 'number' },
      { key: 'warehouse_location', label: 'Warehouse' },
      { key: 'bin_number', label: 'Bin Number' },
      { key: 'supplier', label: 'Supplier' },
      { key: 'unit_cost_aud', label: 'Unit Cost (AUD)', type: 'number' }
    ]
  },
  procedure_materials: {
    label: 'Procedure Materials',
    columns: [
      { key: 'procedure_id', label: 'Proc ID', isPk: true },
      { key: 'item_id', label: 'Item ID', isPk: true },
      { key: 'qty_required', label: 'Qty Required', type: 'number' },
      { key: 'notes', label: 'Notes' }
    ]
  },
  work_orders: {
    label: 'Work Orders',
    columns: [
      { key: 'work_order_id', label: 'WO ID', isPk: true },
      { key: 'title', label: 'Title' },
      { key: 'work_type', label: 'Work Type' },
      { key: 'status', label: 'Status' },
      { key: 'priority', label: 'Priority' },
      { key: 'location_id', label: 'Location ID' },
      { key: 'equipment_id', label: 'Equipment ID' },
      { key: 'procedure_id', label: 'Proc ID' },
      { key: 'scheduled_date', label: 'Scheduled Date', type: 'date' },
      { key: 'estimated_hrs', label: 'Est Hrs', type: 'number' },
      { key: 'special_notes', label: 'Notes' }
    ]
  },
  users: {
    label: 'Users',
    columns: [
      { key: 'id', label: 'User ID', isPk: true, type: 'number' },
      { key: 'name', label: 'Name' },
      { key: 'email', label: 'Email' },
      { key: 'role', label: 'Role' }
    ]
  }
};

/**
 * *
 *  * Data Manager functionality.
 *  * @returns {any} The computed result.
 */
export const DataManager = () => {
  const [activeTab, setActiveTab] = useState<string>('locations');
  const [data, setData] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  
  // Row addition logic
  const [showAddRow, setShowAddRow] = useState(false);
  const [newRow, setNewRow] = useState<Record<string, any>>({});
  const [saving, setSaving] = useState(false);
  
  // Row editing logic
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [editRowData, setEditRowData] = useState<Record<string, any>>({});
  
  const schema = DOMAIN_SCHEMAS[activeTab];

  const loadData = async (domain: string) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getTableData(domain);
      setData(res.results || []);
    } catch (err: any) {
      console.error(err);
      setError(err.message || 'Failed to load data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData(activeTab);
    setNewRow({});
    setShowAddRow(false);
    setEditingIndex(null);
  }, [activeTab]);

  const handleSaveRow = async (isEdit: boolean = false) => {
    setSaving(true);
    setError(null);
    try {
      const payload = { ...(isEdit ? editRowData : newRow) };
      for (const col of schema.columns) {
        if (col.type === 'number' && payload[col.key]) {
          payload[col.key] = Number(payload[col.key]);
        }
      }
      await api.upsertTableData(activeTab, payload);
      
      if (isEdit) {
        setEditingIndex(null);
        setEditRowData({});
      } else {
        setShowAddRow(false);
        setNewRow({});
      }
      await loadData(activeTab);
    } catch (err: any) {
      console.error(err);
      setError(err.message || 'Failed to save row');
    } finally {
      setSaving(false);
    }
  };

  const startEdit = (idx: number, row: any) => {
    setEditingIndex(idx);
    setEditRowData({ ...row });
  };

  return (
    <div className="flex flex-col h-full bg-white dark:bg-gray-900 rounded-xl border border-gray-200 dark:border-gray-800 shadow-sm overflow-hidden overflow-y-auto">
      <div className="flex items-center justify-between p-4 border-b border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-800/50">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-indigo-100 dark:bg-indigo-900/30 text-indigo-600 dark:text-indigo-400 rounded-lg">
            <Database size={20} />
          </div>
          <div>
            <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Data Manager</h2>
            <p className="text-sm text-gray-500 dark:text-gray-400">Direct database entry as an alternative to Excel uploads</p>
          </div>
        </div>
        <button
          onClick={() => loadData(activeTab)}
          className="p-2 text-gray-500 hover:bg-gray-200 dark:hover:bg-gray-700 rounded-md transition-colors"
        >
          <RefreshCw size={18} className={clsx(loading && "animate-spin")} />
        </button>
      </div>

      <div className="flex px-4 pt-4 border-b border-gray-200 dark:border-gray-800 overflow-x-auto custom-scrollbar">
        {Object.entries(DOMAIN_SCHEMAS).map(([key, domainInfo]) => (
          <button
            key={key}
            onClick={() => setActiveTab(key)}
            className={clsx(
              "px-4 py-2 border-b-2 text-sm font-medium whitespace-nowrap transition-colors",
              activeTab === key 
                ? "border-indigo-500 text-indigo-600 dark:text-indigo-400" 
                : "border-transparent text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
            )}
          >
            {domainInfo.label}
          </button>
        ))}
      </div>

      {error && (
        <div className="m-4 p-3 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-red-600 dark:text-red-400 text-sm rounded-lg">
          {error}
        </div>
      )}

      <div className="p-4 flex-1 overflow-auto">
        <div className="mb-4 flex justify-end">
          <button
            onClick={() => setShowAddRow(!showAddRow)}
            className="flex items-center gap-2 px-3 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-medium rounded-lg transition-colors"
          >
            {showAddRow ? <X size={16} /> : <Plus size={16} />}
            {showAddRow ? "Cancel" : "Add Row"}
          </button>
        </div>

        {showAddRow && (
          <div className="mb-6 p-4 bg-gray-50 dark:bg-gray-800/50 rounded-xl border border-gray-200 dark:border-gray-700">
            <h3 className="text-sm font-semibold text-gray-900 dark:text-white mb-3">Add New {schema.label}</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              {schema.columns.map((col) => (
                <div key={col.key}>
                  <label className="block text-xs font-medium text-gray-700 dark:text-gray-300 mb-1">
                    {col.label}
                  </label>
                  <input
                    type={col.type || 'text'}
                    value={newRow[col.key] || ''}
                    onChange={(e) => setNewRow({ ...newRow, [col.key]: e.target.value })}
                    className="w-full px-3 py-1.5 bg-white dark:bg-gray-900 border border-gray-300 dark:border-gray-600 rounded-md text-sm text-gray-900 dark:text-white focus:ring-2 focus:ring-indigo-500"
                  />
                </div>
              ))}
            </div>
            <div className="mt-4 flex justify-end">
              <button
                disabled={saving}
                onClick={() => handleSaveRow(false)}
                className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-sm font-medium rounded-lg transition-colors"
              >
                <Save size={16} /> {saving ? "Saving..." : "Save Row"}
              </button>
            </div>
          </div>
        )}

        <div className="overflow-x-auto rounded-lg border border-gray-200 dark:border-gray-800 custom-scrollbar">
          <table className="w-full text-sm text-left text-gray-500 dark:text-gray-400">
            <thead className="text-xs text-gray-700 uppercase bg-gray-50 dark:bg-gray-800/80 dark:text-gray-300">
              <tr>
                <th className="px-4 py-3 w-16 text-center">Actions</th>
                {schema.columns.map((col) => (
                  <th key={col.key} className="px-4 py-3 whitespace-nowrap">{col.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={schema.columns.length + 1} className="px-4 py-8 text-center">
                    <div className="animate-pulse flex items-center justify-center gap-2">
                       <RefreshCw className="animate-spin" size={16}/> Loading...
                    </div>
                  </td>
                </tr>
              ) : data.length === 0 ? (
                <tr>
                   <td colSpan={schema.columns.length + 1} className="px-4 py-8 text-center text-gray-500">
                     No records found for {schema.label}.
                   </td>
                </tr>
              ) : (
                data.map((row, idx) => (
                  <tr key={idx} className="bg-white dark:bg-gray-900 border-b dark:border-gray-800 hover:bg-gray-50 dark:hover:bg-gray-800/50 group">
                    <td className="px-4 py-3 whitespace-nowrap text-center">
                      {editingIndex === idx ? (
                        <div className="flex items-center justify-center gap-2">
                          <button onClick={() => handleSaveRow(true)} disabled={saving} className="text-green-600 hover:text-green-700 disabled:opacity-50" title="Save">
                            <Check size={16} />
                          </button>
                          <button onClick={() => setEditingIndex(null)} className="text-gray-500 hover:text-gray-700" title="Cancel">
                            <X size={16} />
                          </button>
                        </div>
                      ) : (
                        <button onClick={() => startEdit(idx, row)} className="text-gray-400 hover:text-indigo-600 opacity-0 group-hover:opacity-100 transition-opacity" title="Edit row">
                          <Edit2 size={16} />
                        </button>
                      )}
                    </td>
                    {schema.columns.map((col) => (
                      <td key={col.key} className="px-4 py-3 whitespace-nowrap">
                        {editingIndex === idx ? (
                          <input
                            type={col.type || 'text'}
                            value={editRowData[col.key] || ''}
                            onChange={(e) => setEditRowData({ ...editRowData, [col.key]: e.target.value })}
                            disabled={col.isPk}
                            className={clsx(
                              "w-full px-2 py-1 min-w-[100px] text-sm border rounded focus:ring-1 focus:ring-indigo-500",
                              col.isPk
                                ? "bg-gray-100 text-gray-500 border-gray-200 dark:bg-gray-800 dark:border-gray-700 dark:text-gray-400 cursor-not-allowed"
                                : "bg-white text-gray-900 border-indigo-300 dark:bg-gray-800 dark:border-indigo-600 dark:text-white"
                            )}
                          />
                        ) : (
                          row[col.key] !== null ? String(row[col.key]) : '-'
                        )}
                      </td>
                    ))}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
