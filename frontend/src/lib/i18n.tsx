import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export type Lang = 'en' | 'ar'

export const ARABIC: Record<string, string> = {
  'Cannot reach the backend': 'تعذّر الوصول إلى الخادم',
  'Start it with': 'شغّله بالأمر',
  'in the backend folder, then reload this page.': 'داخل مجلد backend، ثم أعد تحميل الصفحة.',
  'Add logo': 'إضافة شعار',
  'Add photo': 'إضافة صورة',
  'Sites': 'مواقعي',
  'Undo change': 'تراجع',
  'Go back to the previous saved version': 'الرجوع إلى النسخة المحفوظة السابقة',
  'History': 'النسخ',
  'Orders': 'الطلبات',
  'Styles': 'التصاميم',
  'Approve': 'اعتماد',
  'Publish': 'نشر',
  'Published': 'منشور',
  'Your sketch': 'رسمتك',
  'Your website': 'موقعك',
  '- building...': '- جارٍ البناء...',
  'desktop': 'كمبيوتر',
  'mobile': 'موبايل',
  'Pages': 'الصفحات',
  'This site is open in another tab, so this one is view only.': 'هذا الموقع مفتوح في تبويب آخر، لذلك هذا التبويب للمشاهدة فقط.',
  'Edit here instead': 'التعديل من هنا',
  'Back to v{number}: {label}': 'رجعنا إلى النسخة {number}: {label}',
  'Approved as v{number}. Ready to publish.': 'تم الاعتماد كنسخة {number}. جاهز للنشر.',
  'Live at {url}': 'الموقع يعمل على {url}',
  'Add this photo to the page': 'أضف هذه الصورة إلى الصفحة',
  'Adding the photo to the page...': 'جارٍ إضافة الصورة إلى الصفحة...',
  'Photo uploaded. Say where it should go, then send.': 'تم رفع الصورة. اكتب أين تريد وضعها ثم أرسل.',
  'New order received.': 'وصل طلب جديد.',
  'The free AI limit for today is used up, so the assistant is using the low-cost model until {time}.': 'نفد حد الذكاء الاصطناعي المجاني لهذا اليوم، لذلك يستخدم المساعد النموذج منخفض التكلفة حتى الساعة {time}.',
  'Logo added to your site.': 'تمت إضافة الشعار إلى موقعك.',
  'Not connected to the backend. Reconnect and try again.': 'لا يوجد اتصال بالخادم. أعد الاتصال وحاول مرة أخرى.',
  'This browser no longer has access to this site. Open another one from Sites.': 'هذا المتصفح لم يعد يملك صلاحية هذا الموقع. افتح موقعًا آخر من «مواقعي».',
  'Choose a PNG, JPEG, or WebP logo.': 'اختر شعارًا بصيغة PNG أو JPEG أو WebP.',
  'Choose a logo smaller than 2 MB.': 'اختر شعارًا أصغر من 2 ميغابايت.',
  'Could not prepare this image.': 'تعذّر تجهيز هذه الصورة.',
  'This logo is too detailed. Choose a smaller image.': 'هذا الشعار كبير جدًا. اختر صورة أصغر.',
  'This browser does not have access to this site.': 'هذا المتصفح لا يملك صلاحية هذا الموقع.',
  'This photo is too large.': 'هذه الصورة كبيرة جدًا.',
  'Choose a PNG, JPEG, WebP or GIF image.': 'اختر صورة بصيغة PNG أو JPEG أو WebP أو GIF.',
  'This site has reached its limit of uploaded photos.': 'وصل هذا الموقع إلى الحد الأقصى للصور.',
  'Too many photos at once. Try again later.': 'صور كثيرة دفعة واحدة. حاول لاحقًا.',
  'Too many new sites from this address. Try again later.': 'مواقع جديدة كثيرة من هذا العنوان. حاول لاحقًا.',
  'nothing to undo': 'لا يوجد ما يمكن التراجع عنه',
  'Approve a version before publishing.': 'اعتمد نسخة قبل النشر.',
  'Draw a layout on the canvas, or describe the website you want here. Then keep chatting to change anything.':
    'ارسم تصميمًا على اللوحة، أو صف الموقع الذي تريده هنا. ثم تابع المحادثة لتغيير أي شيء.',
  'Not connected to the backend. Your message is still here; try again when reconnected.':
    'لا يوجد اتصال بالخادم. رسالتك ما زالت هنا؛ حاول مرة أخرى عند عودة الاتصال.',
  'Waiting for the AI model... {seconds}s': 'بانتظار نموذج الذكاء الاصطناعي... {seconds} ث',
  'Describe your website or a change... (Enter to send, Shift+Enter for a new line)':
    'صف موقعك أو التعديل المطلوب... (Enter للإرسال، Shift+Enter لسطر جديد)',
  'Add OPENROUTER_API_KEY to backend/.env to enable the assistant': 'أضف OPENROUTER_API_KEY إلى backend/.env لتفعيل المساعد',
  'Send': 'إرسال',
  'Attach image': 'إرفاق صورة',
  'Remove image': 'إزالة الصورة',
  'Uploading image...': 'جارٍ رفع الصورة...',
  'You can attach up to {count} images.': 'يمكنك إرفاق {count} صور كحد أقصى.',
  'Describe your website or a change, or attach an image... (Enter to send, Shift+Enter for a new line)':
    'صف موقعك أو التعديل المطلوب، أو أرفق صورة... (Enter للإرسال، Shift+Enter لسطر جديد)',
  'Send up to 4 images at a time.': 'أرسل 4 صور كحد أقصى في المرة الواحدة.',
  'An attached image was not found for this site.': 'لم يتم العثور على إحدى الصور المرفقة لهذا الموقع.',
  'Close': 'إغلاق',
  'Ready': 'جاهز',
  'Connecting': 'جارٍ الاتصال',
  'Reconnecting': 'إعادة الاتصال',
  'AI polishing': 'الذكاء الاصطناعي يحسّن',
  'Building your site': 'جارٍ بناء موقعك',
  'AI error': 'خطأ في الذكاء الاصطناعي',
  'AI off': 'الذكاء الاصطناعي متوقف',
  'AI request failed': 'فشل طلب الذكاء الاصطناعي',
  'Draw on the canvas or describe what you want in the chat': 'ارسم على اللوحة أو صف ما تريده في المحادثة',
  'Waiting for the backend': 'بانتظار الخادم',
  'Set OPENROUTER_API_KEY in backend/.env to enable the AI layer': 'أضف OPENROUTER_API_KEY إلى backend/.env لتفعيل الذكاء الاصطناعي',
  'Style options': 'خيارات التصميم',
  'Rendering options...': 'جارٍ تجهيز الخيارات...',
  'applying': 'جارٍ التطبيق',
  'current': 'الحالية',
  'use': 'استخدام',
  'Version history': 'سجل النسخ',
  'Name this version': 'اسم هذه النسخة',
  'Save': 'حفظ',
  'No versions yet.': 'لا توجد نسخ بعد.',
  'approved': 'معتمدة',
  'Restore': 'استرجاع',
  'Orders & inquiries': 'الطلبات والاستفسارات',
  'Submissions from your published website.': 'الرسائل الواردة من موقعك المنشور.',
  'No submissions yet. New requests will appear here.': 'لا توجد رسائل بعد. ستظهر الطلبات الجديدة هنا.',
  'Show older submissions': 'عرض الرسائل الأقدم',
  'All': 'الكل',
  'New': 'جديد',
  'Done': 'تم',
  'Cancelled': 'ملغي',
  'Mark done': 'تم التنفيذ',
  'Cancel order': 'إلغاء الطلب',
  'Reopen': 'إعادة فتح',
  'No submissions with this status.': 'لا توجد رسائل بهذه الحالة.',
  'Your sites': 'مواقعك',
  'Sites are saved to this browser. Use a private link to open one on another device.':
    'تُحفظ المواقع في هذا المتصفح. استخدم الرابط الخاص لفتح موقع على جهاز آخر.',
  'New site': 'موقع جديد',
  'No saved sites in this browser yet.': 'لا توجد مواقع محفوظة في هذا المتصفح بعد.',
  'Site name': 'اسم الموقع',
  'Open now': 'مفتوح الآن',
  'Open': 'فتح',
  'Private link': 'رابط خاص',
  'Delete': 'حذف',
  'Private link copied. Anyone who has it can edit this site, so keep it safe.': 'تم نسخ الرابط الخاص. كل من يملكه يستطيع تعديل الموقع، فاحتفظ به بأمان.',
  'Could not copy the link in this browser.': 'تعذّر نسخ الرابط في هذا المتصفح.',
  'Delete "{name}" with its versions and orders? This cannot be undone.': 'حذف «{name}» مع نسخه وطلباته؟ لا يمكن التراجع عن ذلك.',
  'Publishing serves your latest approved version at its own address.': 'النشر يعرض آخر نسخة معتمدة على عنوانها الخاص.',
  'Approved': 'معتمدة',
  '(current version)': '(النسخة الحالية)',
  '(an older version)': '(نسخة أقدم)',
  'Nothing approved yet': 'لا توجد نسخة معتمدة بعد',
  'Approve current page': 'اعتماد الصفحة الحالية',
  'Lowercase letters, numbers and single hyphens only.': 'أحرف إنجليزية صغيرة وأرقام وشرطات مفردة فقط.',
  'Live': 'يعمل الآن',
  'Unpublish': 'إيقاف النشر',
  'Publishing...': 'جارٍ النشر...',
  'Republish': 'إعادة النشر',
  'Data': 'البيانات',
  'Site data': 'بيانات الموقع',
  'Tables your site keeps, such as bookings and stock.': 'الجداول التي يحفظها موقعك، مثل الحجوزات والمخزون.',
  'Bookings table': 'جدول الحجوزات',
  'Stock table': 'جدول المخزون',
  'No tables yet. Add one above, or ask the chat for a booking form or a stock list.': 'لا توجد جداول بعد. أضف جدولًا من الأعلى، أو اطلب من المحادثة نموذج حجز أو قائمة مخزون.',
  'Add row': 'إضافة صف',
  'Download CSV': 'تنزيل CSV',
  'Delete table': 'حذف الجدول',
  'Delete the {title} table and all its rows?': 'حذف جدول {title} وكل صفوفه؟',
  'Delete this row?': 'حذف هذا الصف؟',
  'Status': 'الحالة',
  'From the site': 'من الموقع',
  'Edit': 'تعديل',
  'Cancel': 'إلغاء',
  'Yes': 'نعم',
  'No': 'لا',
  'No rows yet.': 'لا توجد صفوف بعد.',
  'Show older rows': 'عرض الصفوف الأقدم',
  'Details that visitors send are deleted automatically after 90 days.': 'تُحذف البيانات التي يرسلها الزوار تلقائيًا بعد 90 يومًا.',
  'Rules': 'القواعد',
  'Visitors can add rows from the live site': 'يستطيع الزوار إضافة صفوف من الموقع المنشور',
  'Limit how many fit in each slot': 'حدّ أقصى لكل موعد',
  'At most': 'بحد أقصى',
  'Counting': 'طريقة العدّ',
  'rows': 'صفوف',
  'for each': 'لكل',
  'Take each row from stock': 'اخصم كل صف من المخزون',
  'item from': 'الصنف من',
  'how many from': 'الكمية من',
  'one each': 'واحد لكل صف',
  'Save rules': 'حفظ القواعد',
}

export function translate(lang: Lang, text: string, values: Record<string, string | number> = {}): string {
  const template = lang === 'ar' ? ARABIC[text] ?? text : text
  return template.replace(/\{(\w+)\}/g, (whole, key: string) => (key in values ? String(values[key]) : whole))
}

const STORAGE_KEY = 'sketch2site.language'

function initialLanguage(): Lang {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'ar' || saved === 'en') return saved
  } catch {
  }
  return navigator.language?.toLowerCase().startsWith('ar') ? 'ar' : 'en'
}

interface I18n {
  lang: Lang
  t: (text: string, values?: Record<string, string | number>) => string
  toggleLang: () => void
}

const I18nContext = createContext<I18n>({ lang: 'en', t: (text) => text, toggleLang: () => undefined })

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>(initialLanguage)

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr'
    try {
      localStorage.setItem(STORAGE_KEY, lang)
    } catch {
    }
  }, [lang])

  const t = useCallback((text: string, values?: Record<string, string | number>) => translate(lang, text, values), [lang])
  const toggleLang = useCallback(() => setLang((current) => (current === 'ar' ? 'en' : 'ar')), [])
  const value = useMemo(() => ({ lang, t, toggleLang }), [lang, t, toggleLang])

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export const useI18n = () => useContext(I18nContext)
