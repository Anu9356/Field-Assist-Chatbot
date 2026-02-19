import React, { useState, useMemo } from 'react';
import { Edit2, Trash2, Eye, ArrowUp, ArrowDown, Loader2 } from 'lucide-react';
import type { Document } from '../../../types';
import { MetadataModal } from '../metadata_modal/metadata'; 
import { api } from '../../../services/api'; 
import styles from './document_list.module.css';

interface Props {
  documents: Document[];
  onRefresh: () => void; 
  onUpdate: (id: string, data: Partial<Document>) => void;
}

type SortField = 'name' | 'size' | 'uploaded_at' | 'status';

export const DocumentList: React.FC<Props> = ({ documents, onRefresh, onUpdate }) => {
  const [filter, setFilter] = useState('');
  const [sortField, setSortField] = useState<SortField>('uploaded_at');
  const [sortAsc, setSortAsc] = useState(false);
  const [editingDoc, setEditingDoc] = useState<Document | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  // Sorting Logic
  const filteredDocs = useMemo(() => {
    let docs = documents.filter(d => d.name.toLowerCase().includes(filter.toLowerCase()));
    return docs.sort((a, b) => {
      const valA = a[sortField]?.toString().toLowerCase() || '';
      const valB = b[sortField]?.toString().toLowerCase() || '';
      if (valA < valB) return sortAsc ? -1 : 1;
      if (valA > valB) return sortAsc ? 1 : -1;
      return 0;
    });
  }, [documents, filter, sortField, sortAsc]);

  const handleHeaderClick = (field: SortField) => {
    if (sortField === field) setSortAsc(!sortAsc);
    else { setSortField(field); setSortAsc(true); }
  };

  const handleView = (doc: Document) => {
    if (doc.file_url) {
      window.open(doc.file_url, '_blank', 'noopener,noreferrer');
    }
  };

  const handleDeleteClick = async (doc: Document) => {
    if (!window.confirm(`Are you sure you want to delete "${doc.name}"?`)) {
      return;
    }

    setDeletingId(doc.id); 
    
    try {
      await api.deleteDocument(doc.id);
      onRefresh(); 
    } catch (err) {
      console.error("Delete failed", err);
      alert("Failed to delete document.");
    } finally {
      setDeletingId(null); 
    }
  };

  const SortIcon = ({ field }: { field: SortField }) => {
    if (sortField !== field) return null;
    return sortAsc ? <ArrowUp size={14} className="inline ml-1"/> : <ArrowDown size={14} className="inline ml-1"/>;
  };

  return (
    <div>
      <div className={styles.toolbar}>
        <input 
          type="text" 
          placeholder="Filter documents..." 
          className={styles.search}
          value={filter}
          onChange={e => setFilter(e.target.value)}
        />
      </div>

      <table className={styles.table}>
        <thead>
          <tr>
            <th className={styles.th} onClick={() => handleHeaderClick('name')}>Name <SortIcon field="name"/></th>
            <th className={styles.th}>Tags</th>
            <th className={styles.th} onClick={() => handleHeaderClick('size')}>Size <SortIcon field="size"/></th>
            <th className={styles.th} onClick={() => handleHeaderClick('status')}>Status <SortIcon field="status"/></th>
            <th className={styles.th} style={{ textAlign: 'right' }}>Actions</th>
          </tr>
        </thead>
        <tbody>
          {filteredDocs.map(doc => (
            <tr key={doc.id} style={{ opacity: deletingId === doc.id ? 0.5 : 1 }}>
              <td className={styles.td}>
                <div className="font-medium" title={doc.name}>{doc.name}</div>
                {/* --- FIX IS HERE: Check if uploaded_at exists before splitting --- */}
                <div className="text-xs text-gray-500">
                    {doc.uploaded_at ? doc.uploaded_at.split('T')[0] : 'Just now'}
                </div>
              </td>
              <td className={styles.td}>
                {doc.tags?.slice(0, 2).map(tag => <span key={tag} className={styles.tag}>{tag}</span>)}
              </td>
              <td className={styles.td}>{doc.size}</td>
              <td className={styles.td}>
                <span className={`${styles.badge} ${
                  doc.status === 'Indexed' ? styles.badgeReady : styles.badgeIndexing
                }`}>
                  {doc.status}
                </span>
              </td>
              <td className={styles.td} style={{ textAlign: 'right' }}>
                <button 
                  className={styles.actionBtn} 
                  onClick={() => handleView(doc)}
                  disabled={!doc.file_url}
                  style={{ opacity: doc.file_url ? 1 : 0.5 }}
                >
                  <Eye size={16} />
                </button>
                <button 
                  className={styles.actionBtn} 
                  onClick={() => setEditingDoc(doc)}
                >
                  <Edit2 size={16} />
                </button>
                <button 
                  className={styles.actionBtn} 
                  title="Delete"
                  onClick={() => handleDeleteClick(doc)} 
                  disabled={deletingId === doc.id} 
                >
                  {deletingId === doc.id ? (
                    <Loader2 size={16} className="animate-spin text-red-500" />
                  ) : (
                    <Trash2 size={16} />
                  )}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {editingDoc && (
        <MetadataModal 
          doc={editingDoc} 
          isOpen={true} 
          onClose={() => setEditingDoc(null)} 
          onSave={onUpdate}
        />
      )}
    </div>
  );
};