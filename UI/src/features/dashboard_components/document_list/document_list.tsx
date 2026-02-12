import React, { useState, useMemo } from 'react';
import { Edit2, Trash2, Eye, ArrowUp, ArrowDown } from 'lucide-react';
import type { Document } from '../../../types';
import { MetadataModal } from '../metadata_modal/metadata'; // Ensure this matches file path
import styles from './document_list.module.css';

interface Props {
  documents: Document[];
  onDelete: (id: string) => void;
  onUpdate: (id: string, data: Partial<Document>) => void;
}

type SortField = 'name' | 'size' | 'uploaded_at' | 'status';

export const DocumentList: React.FC<Props> = ({ documents, onDelete, onUpdate }) => {
  const [filter, setFilter] = useState('');
  const [sortField, setSortField] = useState<SortField>('uploaded_at');
  const [sortAsc, setSortAsc] = useState(false);
  const [editingDoc, setEditingDoc] = useState<Document | null>(null);

  // Sorting & Filtering Logic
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

  const SortIcon = ({ field }: { field: SortField }) => {
    if (sortField !== field) return null;
    return sortAsc ? <ArrowUp size={14} className="inline ml-1"/> : <ArrowDown size={14} className="inline ml-1"/>;
  };

  return (
    <div>
      {/* 1. Filter Toolbar */}
      <div className={styles.toolbar}>
        <input 
          type="text" 
          placeholder="Filter documents..." 
          className={styles.search}
          value={filter}
          onChange={e => setFilter(e.target.value)}
        />
      </div>

      {/* 2. Data Grid */}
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
            <tr key={doc.id}>
              <td className={styles.td}>
                <div className="font-medium">{doc.name}</div>
                <div className="text-xs text-gray-500">{doc.uploaded_at.split('T')[0]}</div>
              </td>
              <td className={styles.td}>
                {doc.tags?.slice(0, 2).map(tag => (
                  <span key={tag} className={styles.tag}>{tag}</span>
                ))}
                {doc.tags && doc.tags.length > 2 && <span className="text-xs text-gray-400">+{doc.tags.length - 2}</span>}
              </td>
              <td className={styles.td}>{doc.size}</td>
              <td className={styles.td}>
                <span className={`${styles.badge} ${
                  doc.status === 'Ready' ? styles.badgeReady : 
                  doc.status === 'Indexing' ? styles.badgeIndexing : styles.badgeError
                }`}>
                  {doc.status}
                </span>
              </td>
              <td className={styles.td} style={{ textAlign: 'right' }}>
                <button className={styles.actionBtn} title="View"><Eye size={16} /></button>
                <button 
                  className={styles.actionBtn} 
                  title="Edit Metadata"
                  onClick={() => setEditingDoc(doc)}
                >
                  <Edit2 size={16} />
                </button>
                <button 
                  className={styles.actionBtn} 
                  title="Delete"
                  onClick={() => onDelete(doc.id)}
                >
                  <Trash2 size={16} />
                </button>
              </td>
            </tr>
          ))}
          {filteredDocs.length === 0 && (
            <tr><td colSpan={5} className="p-4 text-center text-gray-400">No documents found</td></tr>
          )}
        </tbody>
      </table>

      {/* 3. Edit Modal */}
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