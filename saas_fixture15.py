"""Queuebird demo. Local support queue and independently declared test examples."""
import csv
from io import StringIO
from datetime import date,timedelta
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QLineEdit,QComboBox,QLabel,QPushButton

BUILDS=('4.2.0','4.2.1','4.2.2')
PROJECT='Queuebird Demo'
# Only the simulator uses these rows. The audit vectors below have explicit expected answers.
ROWS=((102,'Open','North','Ada',12),(103,'Done','West','Sam',2),(104,'Open','West','Jo',10),(105,'Hold','North','Sam',3))
def simulate(n,b,text,compact):
    if n==1:
        s,region=text.split('/')
        return ' '.join(str(k) for k,status,r,_,_ in ROWS if s==status and (r==region or (b in (0,2) and region=='West')))
    if n==2:
        ids=text.split(',')
        return ', '.join(sorted(ids,key=str if not b else int))
    if n==3:
        actual=text if b else text.strip(' ')
        return 'Saved' if (actual.strip() if b else actual) else 'Required'
    if n==4:
        out=StringIO()
        csv.writer(out).writerow([text])
        return out.getvalue().strip() if b==1 else text
    if n==5:
        start,count=text.split('/')
        day=date.fromisoformat(start)
        left=int(count)
        while left:
            day+=timedelta(days=1)
            if not b or day.weekday()<5:left-=1
        return day.isoformat()
    if n==6:
        count=1+len(text.split(','))//2 if b==0 else (len(text.split(','))+1)//2
        return f'{count} page'+('s' if count!=1 else '')
    if n==7:
        return str(int(text))
    if n==8:
        role,op=text.split('/')
        return 'Hidden' if role=='Reader' and (op=='Edit' or b==1) else 'Visible'
    if n==9:
        return text[:6] if compact and b<2 else text
    if n==10:
        names=[x for x in text.split(',') if x]
        count=len(set(names) if b==1 else set(x.casefold() for x in names) if b else names)
        return f'{count} tag'+('s' if count!=1 else '')
    return 'Included' if text in {'Open','Hold'} else 'Excluded'

# title, severity, area, policy, positive case followed by two controls.
VECTORS=[
('Open/West also returns ticket 102 from North','Critical','Combined filters','Match both filters.',('Open/West','104'),('Open/North','102'),('Hold/North','105')),
('Ticket numbers sort as text','Medium','Sort ticket IDs','Use numeric ascending order.',('2,11,3','2, 3, 11'),('10,12','10, 12'),('9,4','4, 9')),
('A subject containing only a tab can be saved','High','Create ticket','Reject whitespace-only subjects.',('TAB','Required'),('Fix export','Saved'),('','Required')),
('A comma in a subject creates a second CSV field','High','Export subject','One subject must remain one CSV field.',('Late, urgent','"Late, urgent"'),('Late','Late'),('102','102')),
('Due date falls on the weekend','High','Response deadline','Count business days after the start date.',('2026-11-06/1','2026-11-09'),('2026-11-02/2','2026-11-04'),('2026-11-04/0','2026-11-04')),
('Last page is empty for an even ticket count','Low','List pages','Two tickets per page, no empty page.',('1,2,3,4','2 pages'),('1','1 page'),('1,2,3','2 pages')),
('Saved reference loses leading zeros','High','Account reference','Preserve all digits in a reference.',('0042','0042'),('42','42'),('101','101')),
('Reader sees an export action','High','Toolbar by role','Only editors see export. Toolbar visibility only.',('Reader/Export','Hidden'),('Reader/Edit','Hidden'),('Editor/Export','Visible')),
('Compact preview clips the end of a ticket code','Medium','Ticket badge','Show the complete code in compact and wide layouts.',('NORTH-1098','NORTH-1098'),('WE-12','WE-12'),('N-1','N-1')),
('The same tag can be saved twice','Low','Tag editor','Count each distinct tag once.',('ops,ops','1 tag'),('ops,sales','2 tags'),('docs,ops,billing','3 tags')),
('Should held tickets count toward active volume?','Medium','Volume dashboard','Confirm whether Hold belongs in the active total.',('Hold',None),('Open','Included'),('Done','Excluded'))]
FAILS=({1,2,3,4,5,6,7,8,9,10},{7},{1,4,7,8})
GUIDE={
1:('The list includes work outside the selected region.','Verify each ticket’s region before sharing the list.','Check the region in each ticket.'),
4:('A spreadsheet may shift values into the wrong column.','Quote CSV fields containing commas.','Review affected rows before import.'),
7:('Reference matching may fail after a save.','Store the reference as text.','Compare the saved value with the source.'),
8:('Readers see an action outside their role. Backend access was not tested.','Hide Export for readers.','Do not rely on toolbar visibility for access decisions.'),
9:('A clipped code could point staff to the wrong ticket.','Retest the compact layout on 4.2.2.','Use the wide layout to confirm ticket IDs.'),
11:('Active volume depends on how held work is counted.','Confirm the definition of active volume.','Report held tickets separately.')}

class Queuebird(QWidget):
    def __init__(self):
        super().__init__()
        self.setStyleSheet('QWidget{font-family:Segoe UI;font-size:15px;background:#f5f7fa;color:#152e40;} QComboBox,QLineEdit{background:white;padding:6px;border:1px solid #869bac;} QPushButton{background:#145c58;color:white;border-radius:4px;font-weight:bold;}')
        def label(s,x,y,w,h,style=''):
            l=QLabel(s,self);l.setGeometry(x,y,w,h)
            l.setStyleSheet(style)
            return l
        self.bar=label('',0,0,960,64,'background:#14344a')
        label('Queuebird    /    Support operations',22,8,378,45,'font-size:19px;font-weight:600;background:#14344a;color:white')
        self.email=label('demo-17@queuebird.invalid',670,10,238,40,'background:#14344a;color:white')
        self.title=label('Simulation workspace',30,78,590,48,'font-size:26px;font-weight:600')
        label('Training data     /     No messages are sent',32,127,550,28,'color:#4b6072')
        self.op=QComboBox(self);self.op.addItems([v[2] for v in VECTORS]);self.op.setGeometry(30,175,340,44)
        self.version=QComboBox(self);self.version.addItems(BUILDS);self.version.setGeometry(389,175,192,44)
        label('Test input',30,238,320,25)
        self.entry=QLineEdit(self);self.entry.setGeometry(30,268,355,46)
        self.run=QPushButton('Run preview',self)
        self.run.setGeometry(406,268,175,46)
        self.run.clicked.connect(self.execute)
        label('PREVIEW RESULT',30,342,280,28,'font-weight:600;color:#145c58;font-size:13px')
        self.result=label('',30,382,550,78,'font-size:24px;background:white;padding-left:14px;font-weight:600')
        label('SA-030   /   Sample queue   ·   Local data only',30,482,565,36)
    def execute(self):
        text=self.entry.text()
        try:result=simulate(self.op.currentIndex()+1,self.version.currentIndex(),'\t' if text=='TAB' else text,self.width()<800)
        except (ValueError,IndexError):result='Invalid input'
        self.result.setText(result)
    def check(self,n,b,s,compact):
        self.setFixedSize(680 if compact else 960,540)
        self.email.move(self.width()-258,10)
        self.op.setCurrentIndex(n-1)
        self.version.setCurrentIndex(b)
        self.entry.setText(s)
        self.run.click()
        return self.result.text(),self.grab().toImage()
