import React, { useEffect, useState } from 'react';
import clsx from 'clsx';
import { api } from '../../../services/api';
import { AlertCircle, Clock, CheckCircle, ExternalLink, Filter } from 'lucide-react';
import styles from './discrepancy_manager.module.css';

/**
 * *
 *  * Discrepancy Manager functionality.
 *  * @returns {any} The computed result.
 */
export const DiscrepancyManager: React.FC = () => {
  const [discrepancies, setDiscrepancies] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [replyInput, setReplyInput] = useState<{ [key: string]: string }>({});
  
  const loadData = async () => {
    setLoading(true);
    try {
      const res = await api.getDiscrepancies({ status: statusFilter || undefined });
      setDiscrepancies(res.results);
    } catch (err) {
      console.error("Failed to load discrepancies", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { loadData(); }, [statusFilter]);

  const handleUpdateStatus = async (id: string, status: string) => {
    try {
      const guidance = replyInput[id] || undefined;
      await api.updateDiscrepancy(id, { status, resolution_guidance: guidance });
      setDiscrepancies(prev => prev.map(d => d.id === id ? { ...d, status, resolution_guidance: guidance } : d));
      setReplyInput(prev => { const n = { ...prev }; delete n[id]; return n; });
    } catch (err) {
      alert("Failed to update status");
    }
  };

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'Escalated': return <AlertCircle className="w-4 h-4 text-red-500" />;
      case 'Resolved': return <CheckCircle className="w-4 h-4 text-green-500" />;
      default: return <Clock className="w-4 h-4 text-amber-500" />;
    }
  };

  const getPriorityClass = (priority: string) => {
    switch (priority) {
      case 'Critical': return "bg-red-100 text-red-700 border-red-200";
      case 'High': return "bg-orange-100 text-orange-700 border-orange-200";
      default: return "bg-blue-50 text-blue-700 border-blue-100";
    }
  };

  return (
    <div className={styles.container}>
      <div className={styles.header}>
        <h2 className="text-xl font-bold text-gray-900 dark:text-white">Field Escalations</h2>
        <div className={styles.filters}>
          <Filter className="w-4 h-4 text-gray-400" />
          <select 
            value={statusFilter} 
            onChange={e => setStatusFilter(e.target.value)}
            className={styles.select}
          >
            <option value="">All Statuses</option>
            <option value="Open">Open</option>
            <option value="Escalated">Escalated</option>
            <option value="Resolved">Resolved</option>
          </select>
        </div>
      </div>

      {loading ? (
        <div className="py-12 text-center text-gray-500">Loading reports...</div>
      ) : discrepancies.length === 0 ? (
        <div className="py-12 text-center text-gray-500">No discrepancies reported.</div>
      ) : (
        <div className={styles.list}>
          {discrepancies.map(d => (
            <div key={d.id} className={clsx(styles.card, "bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700")}>
              <div className={styles.cardHeader}>
                <div className={styles.statusGroup}>
                  {getStatusIcon(d.status)}
                  <span className="font-semibold text-gray-900 dark:text-white">{d.status}</span>
                </div>
                <div className={clsx("px-2 py-0.5 rounded text-xs font-medium border", getPriorityClass(d.priority))}>
                  {d.priority} Priority
                </div>
              </div>

              <div className={styles.body}>
                <p className="text-sm text-gray-800 dark:text-gray-200 mb-2 font-medium">{d.description}</p>
                <div className={styles.detailsGrid}>
                  <div className={styles.detailItem}>
                    <span className={styles.detailLabel}>Plan:</span>
                    <span className={styles.detailText}>{d.plan_details || 'N/A'}</span>
                  </div>
                  <div className={styles.detailItem}>
                    <span className={styles.detailLabel}>Reality:</span>
                    <span className={styles.detailText}>{d.reality_details || 'N/A'}</span>
                  </div>
                </div>
                {d.resolution_guidance && (
                  <div className="mt-3 p-3 bg-blue-50 dark:bg-blue-900/20 text-blue-800 dark:text-blue-200 text-sm rounded-lg border border-blue-100 dark:border-blue-800/50">
                    <span className="font-semibold block mb-1">Admin Guidance:</span>
                    {d.resolution_guidance}
                  </div>
                )}
                {d.status !== 'Resolved' && (
                  <div className="mt-3">
                    <textarea 
                      className="w-full text-sm p-2 border border-gray-300 dark:border-gray-600 bg-gray-50 dark:bg-gray-700/50 rounded-lg dark:text-white"
                      placeholder="Enter resolution guidance to send to the technician..."
                      rows={2}
                      value={replyInput[d.id] || ''}
                      onChange={(e) => setReplyInput(prev => ({ ...prev, [d.id]: e.target.value }))}
                    />
                  </div>
                )}
              </div>

              <div className={styles.footer}>
                <div className="text-xs text-gray-500">
                  By {d.technician_name} • {new Date(d.created_at).toLocaleString()}
                </div>
                <div className={styles.actions}>
                  <button 
                    onClick={() => handleUpdateStatus(d.id, d.status === 'Resolved' ? 'Open' : 'Resolved')}
                    className={clsx(styles.actionBtn, d.status === 'Resolved' ? "text-amber-600" : "text-green-600")}
                  >
                    {d.status === 'Resolved' ? 'Reopen' : 'Mark Resolved'}
                  </button>
                  <a 
                    href={`/chat?session_id=${d.session_id}`} 
                    target="_blank" 
                    rel="noopener noreferrer"
                    className={styles.linkBtn}
                  >
                    <ExternalLink className="w-4 h-4 mr-1" />
                    View Chat
                  </a>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
