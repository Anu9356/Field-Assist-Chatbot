import { useEffect, useState } from 'react';
import { FileUploadZone } from '../../features/dashboard_components/file_upload_zone/file_upload_zone';
import { DocumentList } from '../../features/dashboard_components/document_list/document_list'; // Import List
import { useAuth } from '../../context/auth_context';
import { api } from '../../services/api';
import type { Document } from '../../types/index';
import { Toast, type ToastType } from '../../components/ui/toast/toast';
import styles from './admin_dashboard.module.css';

export const AdminDashboard = () => {
  const { logout, user } = useAuth();
  const [documents, setDocuments] = useState<Document[]>([]);
  const [toast, setToast] = useState<{msg: string, type: ToastType} | null>(null);

  useEffect(() => { loadDocs(); }, []);

  const loadDocs = () => {
    api.getDocuments().then(setDocuments).catch(console.error);
  };

  const handleNewFiles = async (files: File[]) => {
    try {
      const uploadedDocs = await api.uploadFiles(files);
      setDocuments(prev => [...uploadedDocs, ...prev]);
      setToast({ msg: "Upload successful", type: 'success' });
    } catch (e) {
      setToast({ msg: "Upload failed", type: 'error' });
      throw e;
    }
  };

  const handleDelete = async (id: string) => {
    if (!confirm("Delete this document?")) return;
    try {
      setDocuments(prev => prev.filter(d => d.id !== id));
      await api.deleteDocument(id);
      setToast({ msg: "Document deleted", type: 'info' });
    } catch (e) {
      loadDocs(); // Revert on error
      setToast({ msg: "Delete failed", type: 'error' });
    }
  };

  const handleUpdate = async (id: string, updates: Partial<Document>) => {
    try {
      setDocuments(prev => prev.map(d => d.id === id ? { ...d, ...updates } : d));
      
      await api.updateDocument(id, updates);
      setToast({ msg: "Metadata saved", type: 'success' });
    } catch (e) {
      loadDocs();
      setToast({ msg: "Update failed", type: 'error' });
    }
  };

  return (
    <div className={styles.container}>
      {toast && <Toast message={toast.msg} type={toast.type} onClose={() => setToast(null)} />}
      
      <header className={styles.header}>
        <div>
          <h1 className={styles.title}>Knowledge Base</h1>
          <p className={styles.subtitle}>Manage equipment manuals and safety guides.</p>
        </div>
        <div className={styles.userControls}>
          <span className={styles.userName}>Admin: {user?.name}</span>
          <button onClick={logout} className={styles.logoutBtn}>Logout</button>
        </div>
      </header>

      <div className={styles.gridLayout}>
        <div className={styles.leftColumn}>
          <div className={`${styles.card} ${styles.cardPadding} ${styles.stickyCard}`}>
            <h2 className={styles.sectionTitle}>Upload Documents</h2>
            <FileUploadZone on_files_accepted={handleNewFiles} />
          </div>
        </div>

        <div className={styles.rightColumn}>
          <div className={`${styles.card} ${styles.cardPadding}`}>
            <h2 className={styles.sectionTitle}>Document Library</h2>
            
            <DocumentList 
              documents={documents} 
              onDelete={handleDelete}
              onUpdate={handleUpdate}
            />
            
          </div>
        </div>
      </div>
    </div>
  );
};