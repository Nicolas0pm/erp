import { useState } from 'react';
import { Anchor, Table, Text } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { paymentsApi } from '@/api/manual/client';
import { ErrorState, FormSkeleton } from '@/shared/components/states';
import { DateText, Money } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { DocumentHeader } from '@/shared/documents/DocumentHeader';
import { ReasonDialog } from '@/shared/documents/ReasonDialog';
import { docHref } from '@/shared/documents/RelatedDocuments';
import { useDocumentActions } from '@/shared/documents/useDocumentActions';
import { usePermissions } from '@/shared/hooks/usePermissions';

export function PaymentDetailPage() {
  const { id = '' } = useParams();
  const { t } = useTranslation('docs');
  const { can } = usePermissions();
  const q = useQuery({ queryKey: ['payment', id], queryFn: () => paymentsApi.get(id) });
  const { busy, error, run } = useDocumentActions([['payments'], ['payment', id], ['supplier-invoices'], ['supplier-invoice'], ['open-items'], ['related']]);
  const [cancelOpen, setCancelOpen] = useState(false);
  if (q.isLoading) return <FormSkeleton fields={5} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const p = q.data;
  return (
    <>
      <DocumentHeader
        back={{ label: t('payments.title'), to: '/treasury/payments' }}
        typeLabel={t(`payments.type.${p.direction}`)}
        number={p.number}
        cancelled={p.status === 'cancelled'}
        badges={<DocStatusBadge status={p.status} />}
        summary={[p.partner.name, <DateText key="d" value={p.date} />, p.payment_method.name, <span key="a">{t('payments.amount')} <Money value={p.amount} currency={p.currency_code} /></span>]}
        menu={[{ key: 'cancel', label: t('payments.actions.cancel'), danger: true, hidden: p.status !== 'posted' || !can('treasury.payment.cancel'), onClick: () => setCancelOpen(true) }]}
        error={error}
        busy={busy !== null}
      />
      {p.reference && <Text size="sm" mb="sm">{t('payments.reference')}: {p.reference}</Text>}
      <Table aria-label={t('payments.allocations')} maw={640} verticalSpacing={6}>
        <Table.Thead><Table.Tr><Table.Th>{t('payments.document')}</Table.Th><Table.Th>{t('list.date')}</Table.Th><Table.Th>{t('list.status')}</Table.Th><Table.Th ta="right">{t('payments.allocated')}</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {p.allocations.map((a) => {
            const href = docHref(a.document);
            return (
              <Table.Tr key={a.document.id}>
                <Table.Td>{href ? <Anchor component={Link} to={href}>{a.document.number}</Anchor> : a.document.number}</Table.Td>
                <Table.Td><DateText value={a.document.date} /></Table.Td>
                <Table.Td><DocStatusBadge status={a.document.status} /></Table.Td>
                <Table.Td ta="right"><Money value={a.amount} /></Table.Td>
              </Table.Tr>
            );
          })}
        </Table.Tbody>
      </Table>
      <ReasonDialog
        opened={cancelOpen} title={t('payments.cancelTitle')} message={t('payments.cancelMessage')} confirmLabel={t('payments.actions.cancel')} danger loading={busy === 'cancel'}
        onClose={() => setCancelOpen(false)}
        onConfirm={(reason) => void (async () => { await run('cancel', () => paymentsApi.cancel(p.id, p.version, reason), t('payments.cancelled')); setCancelOpen(false); })()}
      />
    </>
  );
}
