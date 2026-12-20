'use client';

import { Check, Flag, Pencil, Send, Trash2, X } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import { Avatar, AvatarFallback } from '@/components/ui/avatar';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';

import { useMe } from '@/lib/hooks/use-me';

import { isAuthExpired } from '@/lib/api/client';
import {
  createComment,
  deleteComment,
  listComments,
  REPORT_REASONS,
  reportComment,
  updateComment,
} from '@/lib/api/comments';

import type { Comment, CommentTargetType } from '@/types/social';

interface Props {
  targetType: CommentTargetType;
  targetId: string;
}

/**
 * 범용 댓글 영역. `/api/comments/{target_type}/{target_id}` 를 쓴다.
 * 탑스터 상세도 이 컴포넌트를 쓴다 — 예전엔 `/api/topsters/{id}/comments` 전용 경로를
 * 인라인으로 부르는 사본이 따로 있었으나 같은 테이블이라 그대로 합쳤다(2026-08-26).
 *
 * **비로그인도 쓸 수 있다(2026-08-30).** 로그인하지 않았으면 닉네임 칸이 하나 더 붙고,
 * 비우면 "익명" 으로 들어간다. 본인 확인은 `lib/guest-token.ts` 의 작성자 토큰이 한다.
 *
 * **소유 판정은 서버가 내려주는 `is_mine` 을 그대로 쓴다.** 예전처럼
 * `c.user.id === me?.id` 로 비교하지 않는다 — 게스트 댓글의 주인은 토큰 해시로만 가려지고
 * 프론트에는 평문 토큰만 있어서 그 비교를 프론트가 대신할 수 없다.
 */
export default function CommentSection({ targetType, targetId }: Props) {
  const [comments, setComments] = useState<Comment[]>([]);
  const [text, setText] = useState('');
  const [nickname, setNickname] = useState('');
  /** 수정 중인 댓글 id. null 이면 아무것도 수정 중이 아니다. */
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState('');
  const me = useMe();
  const t = useTranslations('Comments');
  const tAuth = useTranslations('Auth');

  /**
   * 쓰기 실패 토스트. 401 은 로그인이 만료된 것이다 — 쓰기는 토큰 없이 다시 보내지 않으므로
   * (게스트 댓글로 저장되지 않게) 여기로 올라온다. 입력은 지우지 않는다(성공 시에만 비움).
   */
  function failToast(err: unknown, fallback: string) {
    toast.error(isAuthExpired(err) ? tAuth('sessionExpired') : fallback);
  }

  useEffect(() => {
    listComments(targetType, targetId)
      .then(setComments)
      .catch(() => toast.error(t('loadFailed')));
  }, [targetType, targetId, t]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    try {
      // 닉네임은 비로그인일 때만 의미가 있다. 로그인 상태면 서버가 무시하고 계정 닉네임을 쓴다.
      const created = await createComment(
        targetType,
        targetId,
        text.trim(),
        me ? undefined : nickname.trim() || undefined,
      );
      setComments((prev) => [...prev, created]);
      setText('');
    } catch (err) {
      failToast(err, t('createFailed'));
    }
  }

  function startEdit(c: Comment) {
    setEditingId(c.id);
    setEditText(c.content);
  }

  function cancelEdit() {
    setEditingId(null);
    setEditText('');
  }

  async function saveEdit(e: React.FormEvent) {
    e.preventDefault();
    const content = editText.trim();
    if (!editingId || !content) return;
    try {
      // 응답의 edited_at 을 그대로 받아 쓴다 — "(수정됨)" 판정을 프론트에서 흉내내지 않는다.
      const updated = await updateComment(targetType, targetId, editingId, content);
      setComments((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      cancelEdit();
    } catch (err) {
      failToast(err, t('updateFailed'));
    }
  }

  async function remove(commentId: string) {
    try {
      await deleteComment(targetType, targetId, commentId);
      setComments((prev) => prev.filter((c) => c.id !== commentId));
      if (editingId === commentId) cancelEdit();
    } catch (err) {
      failToast(err, t('deleteFailed'));
    }
  }

  async function report(commentId: string, reason: string) {
    try {
      await reportComment(targetType, targetId, commentId, reason);
      // 서버를 다시 부르지 않고 그 줄만 바꾼다 — 신고는 목록의 다른 값을 건드리지 않는다.
      setComments((prev) =>
        prev.map((c) =>
          c.id === commentId ? { ...c, reported_by_me: true, report_count: c.report_count + 1 } : c,
        ),
      );
      toast.success(t('reported'));
    } catch (err) {
      failToast(err, t('reportFailed'));
    }
  }

  return (
    <section>
      <h2 className="font-heading mb-4 text-lg font-bold">
        {t('title', { count: comments.length })}
      </h2>

      {/*
        예전엔 로그인해야만 이 폼이 나왔다. 이제 비로그인도 쓸 수 있고, 대신 닉네임 칸이
        하나 더 붙는다. `me` 가 `undefined` 인 동안(확인 중)에도 폼을 감추지 않는다 —
        감췄다가 나타나면 깜빡인다.
      */}
      <form onSubmit={submit} className="mb-4 flex flex-col gap-2 sm:flex-row">
        {!me && (
          <Input
            value={nickname}
            onChange={(e) => setNickname(e.target.value)}
            placeholder={t('anonymous')}
            maxLength={20}
            aria-label={t('nickname')}
            className="h-9 sm:w-32"
          />
        )}
        <Input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={t('placeholder')}
          aria-label={t('content')}
          className="h-9 sm:flex-1"
        />
        <Button type="submit" size="lg" disabled={!text.trim()}>
          <Send />
          {t('submit')}
        </Button>
      </form>

      {comments.length === 0 ? (
        <p className="text-muted-foreground py-6 text-center text-sm">{t('empty')}</p>
      ) : (
        <div className="flex flex-col gap-2">
          {comments.map((c) => (
            <Card key={c.id} size="sm">
              <CardContent className="flex items-start gap-3">
                <Avatar size="sm">
                  <AvatarFallback>{c.author_nickname[0]?.toUpperCase()}</AvatarFallback>
                </Avatar>
                <div className="min-w-0 flex-1">
                  <p className="text-muted-foreground mb-0.5 flex items-center gap-1.5 text-xs font-medium">
                    {c.author_nickname}
                    {c.edited_at && <span>{t('edited')}</span>}
                  </p>

                  {editingId === c.id ? (
                    <form onSubmit={saveEdit} className="flex gap-2">
                      <Input
                        value={editText}
                        onChange={(e) => setEditText(e.target.value)}
                        className="h-8"
                        aria-label={t('edit')}
                        autoFocus
                        onKeyDown={(e) => {
                          if (e.key === 'Escape') cancelEdit();
                        }}
                      />
                      <Button
                        type="submit"
                        size="icon-sm"
                        disabled={!editText.trim()}
                        aria-label={t('saveEdit')}
                      >
                        <Check />
                      </Button>
                      <Button
                        type="button"
                        size="icon-sm"
                        variant="ghost"
                        onClick={cancelEdit}
                        aria-label={t('cancelEdit')}
                      >
                        <X />
                      </Button>
                    </form>
                  ) : (
                    <p className="text-sm break-words">{c.content}</p>
                  )}
                </div>

                {c.is_mine && editingId !== c.id && (
                  <div className="flex shrink-0 gap-0.5">
                    <Button
                      size="icon-xs"
                      variant="ghost"
                      className="text-muted-foreground hover:text-foreground"
                      onClick={() => startEdit(c)}
                      aria-label={t('edit')}
                    >
                      <Pencil />
                    </Button>
                    <Button
                      size="icon-xs"
                      variant="ghost"
                      className="text-muted-foreground hover:text-destructive"
                      onClick={() => remove(c.id)}
                      aria-label={t('delete')}
                    >
                      <Trash2 />
                    </Button>
                  </div>
                )}

                {/*
                  남의 댓글에만 신고가 붙는다. 사유를 고르는 창을 따로 띄우지 않고 메뉴에서
                  바로 고른다 — `components/ui` 에 `Dialog` 프리미티브가 없고, 신고 하나
                  때문에 새로 들이지 않기로 했다(`OwnerMenu` 와 같은 `DropdownMenu` 를 쓴다).
                  한 번 신고하면 서버가 중복을 막으므로(부분 유니크 인덱스) 버튼도 잠근다.
                */}
                {!c.is_mine && (
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button
                        size="icon-xs"
                        variant="ghost"
                        className="text-muted-foreground hover:text-foreground shrink-0"
                        disabled={c.reported_by_me}
                        aria-label={c.reported_by_me ? t('alreadyReported') : t('report')}
                      >
                        <Flag />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end">
                      <DropdownMenuLabel>{t('reportReason')}</DropdownMenuLabel>
                      {REPORT_REASONS.map((r) => (
                        <DropdownMenuItem key={r} onSelect={() => report(c.id, r)}>
                          {t(`reasons.${r}`)}
                        </DropdownMenuItem>
                      ))}
                    </DropdownMenuContent>
                  </DropdownMenu>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </section>
  );
}
