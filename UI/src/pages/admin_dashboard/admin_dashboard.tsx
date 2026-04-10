import { useEffect, useState, useRef } from 'react';
import clsx from 'clsx';
import { FileUploadZone } from '../../features/dashboard_components/file_upload_zone/file_upload_zone';
import { DocumentList } from '../../features/dashboard_components/document_list/document_list';
import { DiscrepancyManager } from '../../features/dashboard_components/discrepancy_manager/discrepancy_manager';
import { DataManager } from '../../features/dashboard_components/data_manager/data_manager';
import { useAuth } from '../../context/auth_context';
import { api } from '../../services/api';
import type { Document } from '../../types/index';
import { Toast, type ToastType } from '../../components/ui/toast/toast';
import { NotificationBell } from '../../components/notification_bell/notification_bell';
import styles from './admin_dashboard.module.css';

/**
 * *
 *  * Admin Dashboard functionality.
 *  * @returns {any} The computed result.
 */
export const AdminDashboard = () => {
  const { logout, user } = useAuth();
  const [documents, setDocuments] = useState<Document[]>([]);
  const [toast, setToast] = useState<{msg: string, type: ToastType} | null>(null);
  const [activeTab, setActiveTab] = useState<'kb' | 'discrepancies' | 'data'>('kb');
  const listTopRef = useRef<HTMLDivElement>(null);

  useEffect(() => { loadDocs(); }, []);

  const loadDocs = () => {
    api.getDocuments().then(setDocuments).catch(console.error);
  };

  const handleNewFiles = async (files: File[]) => {
    try {
      const uploadedDocs = await api.uploadFiles(files);
      setDocuments(prev => [...uploadedDocs, ...prev]);
      setToast({ msg: "Upload successful", type: 'success' });
      if (listTopRef.current) listTopRef.current.scrollIntoView({ behavior: 'smooth' });
    } catch (e) {
      setToast({ msg: "Upload failed", type: 'error' });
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
    <div className={clsx(styles.container, "bg-gray-50 dark:bg-gray-900 transition-colors duration-300")}>
      {toast && <Toast message={toast.msg} type={toast.type} onClose={() => setToast(null)} />}
      
      <header className={clsx(styles.header, "bg-white dark:bg-gray-800 border-gray-200 dark:border-gray-700")}>
        <div>
          <h1 className={clsx(styles.title, "text-gray-900 dark:text-white")}>Knowledge Base</h1>
          <p className={clsx(styles.subtitle, "text-gray-500 dark:text-gray-400")}>Manage equipment manuals.</p>
        </div>
        <div className={styles.userControls}>
          {/* Notifications */}
          <NotificationBell />
          <span className={clsx(styles.userName, "text-gray-700 dark:text-gray-200")}>Admin: {user?.name}</span>
          <button onClick={logout} className={clsx(styles.logoutBtn, "bg-red-50 text-red-600 hover:bg-red-100 dark:bg-red-900/20 dark:text-red-400")}>Logout</button>
        </div>
      </header>

      <div className="flex border-b border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-6">
        <button 
          onClick={() => setActiveTab('kb')}
          className={clsx(
            "py-4 px-6 text-sm font-medium border-b-2 transition-colors",
            activeTab === 'kb' 
              ? "border-blue-500 text-blue-600" 
              : "border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300"
          )}
        >
          Knowledge Base
        </button>
        <button 
          onClick={() => setActiveTab('discrepancies')}
          className={clsx(
            "py-4 px-6 text-sm font-medium border-b-2 transition-colors",
            activeTab === 'discrepancies' 
              ? "border-blue-500 text-blue-600" 
              : "border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300"
          )}
        >
          Field Escalations
        </button>
        <button 
          onClick={() => setActiveTab('data')}
          className={clsx(
            "py-4 px-6 text-sm font-medium border-b-2 transition-colors",
            activeTab === 'data' 
              ? "border-blue-500 text-blue-600" 
              : "border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300"
          )}
        >
          Data Entry
        </button>
      </div>

      {activeTab === 'kb' ? (
        <div className={styles.gridLayout}>
          <div className={clsx(styles.leftColumn)}>
            <div className={clsx(styles.card, styles.cardPadding, "bg-white dark:bg-gray-800 shadow-sm border border-gray-200 dark:border-gray-700")}>
              <h2 className={clsx(styles.sectionTitle, "text-gray-800 dark:text-white")}>Upload Documents</h2>
              <FileUploadZone on_files_accepted={handleNewFiles} />
            </div>
          </div>

          <div className={clsx(styles.rightColumn)}>
            <div ref={listTopRef} /> 
            <div className={clsx(styles.card, styles.cardPadding, "bg-white dark:bg-gray-800 shadow-sm border border-gray-200 dark:border-gray-700")}>
              <h2 className={clsx(styles.sectionTitle, "text-gray-800 dark:text-white")}>Document Library</h2>
              <DocumentList 
                documents={documents} 
                onRefresh={loadDocs} 
                onUpdate={handleUpdate}
              />
            </div>
          </div>
        </div>
      ) : activeTab === 'discrepancies' ? (
        <div className="max-w-6xl mx-auto p-6">
          <div className="bg-white dark:bg-gray-800 rounded-xl shadow-sm border border-gray-200 dark:border-gray-700">
            <DiscrepancyManager />
          </div>
        </div>
      ) : (
        <div className="max-w-[1400px] mx-auto p-6 h-[800px]">
          <DataManager />
        </div>
      )}
    </div>
  );
};