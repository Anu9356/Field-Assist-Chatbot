import React, { useState } from 'react';
import type { Document } from '../../../types';
import styles from './metadata_modal.module.css';

interface Props {
  doc: Document;
  isOpen: boolean;
  onClose: () => void;
  onSave: (id: string, updates: Partial<Document>) => void;
}

/**
 * *
 *  * Metadata Modal functionality.
 *  * @param {any} { doc, isOpen, onClose, onSave } - The { doc, isOpen, onClose, onSave } parameter.
 *  * @returns {any} The computed result.
 */
export const MetadataModal: React.FC<Props> = ({ doc, isOpen, onClose, onSave }) => {
  const [name, setName] = useState(doc.name);
  const [tags, setTags] = useState(doc.tags?.join(', ') || '');
  const [desc, setDesc] = useState(doc.description || '');

  if (!isOpen) return null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSave(doc.id, {
      name,
      description: desc,
      tags: tags.split(',').map(t => t.trim()).filter(Boolean)
    });
    onClose();
  };

  return (
    <div className={styles.overlay}>
      <form className={styles.modal} onSubmit={handleSubmit}>
        <h3 className={styles.header}>Edit Metadata</h3>
        
        <div className={styles.formGroup}>
          <label className={styles.label}>File Name</label>
          <input className={styles.input} value={name} onChange={e => setName(e.target.value)} />
        </div>

        <div className={styles.formGroup}>
          <label className={styles.label}>Tags (comma separated)</label>
          <input className={styles.input} value={tags} onChange={e => setTags(e.target.value)} placeholder="safety, manual, v2" />
        </div>

        <div className={styles.formGroup}>
          <label className={styles.label}>Description</label>
          <textarea className={styles.textarea} rows={3} value={desc} onChange={e => setDesc(e.target.value)} />
        </div>

        <div className={styles.actions}>
          <button type="button" onClick={onClose} className={styles.cancelBtn}>Cancel</button>
          <button type="submit" className={styles.saveBtn}>Save Changes</button>
        </div>
      </form>
    </div>
  );
};