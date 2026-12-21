export type NotificationOut = {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string | null;
  read_at: string | null;
  created_at: string;
};

export type NotificationListOut = { items: NotificationOut[]; unread: number };
