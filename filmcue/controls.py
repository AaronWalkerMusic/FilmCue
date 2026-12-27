"""Accessible native controls with explicit contrast on the dark workspace."""
from PySide6.QtWidgets import QCheckBox,QStyleOptionButton,QStyle,QComboBox,QListView
from PySide6.QtGui import QPainter,QColor,QPen
from PySide6.QtCore import Qt,QRectF,QPointF

class VisibleComboBox(QComboBox):
    """Explicit dropdown affordance, including editable narrative fields."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.setView(QListView())
        self.setMaxVisibleItems(12)
        self.setMinimumContentsLength(8)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.view().setStyleSheet('QListView{background:#102235;color:#f0f6fc;border:2px solid #79dbc7;outline:0;} QListView::item{padding:7px;min-height:22px;} QListView::item:selected{background:#306c70;color:white;}')
        self.setStyleSheet('QComboBox{padding-right:32px;} QComboBox::drop-down{width:30px;background:#34546c;border-left:1px solid #91b0c7;}')

    def paintEvent(self,event):
        super().paintEvent(event)
        painter=QPainter(self);painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        x=self.width()-17;y=self.height()/2
        painter.setPen(QPen(QColor('#ffffff' if self.isEnabled() else '#8294a4'),2.5,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(x-5,y-2),QPointF(x,y+3));painter.drawLine(QPointF(x,y+3),QPointF(x+5,y-2))

    def wheelEvent(self,event):
        # A wheel over a closed field should scroll the page, not silently edit a hit.
        if self.view().isVisible():super().wheelEvent(event)
        else:event.ignore()

    def showPopup(self):
        self.view().setMinimumWidth(max(260,self.width()))
        # Qt can retain unstyled row positions (17px) while the styled delegate
        # paints taller items (36px), so later rows obscure earlier text until
        # hover repaints it. Reflow after polishing, before positioning the popup.
        self.view().ensurePolished()
        self.view().doItemsLayout()
        super().showPopup()

class VisibleCheckBox(QCheckBox):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.setMinimumHeight(30)
        self.setStyleSheet('QCheckBox{spacing:9px;} QCheckBox::indicator{width:24px;height:24px;}')

    def paintEvent(self,event):
        super().paintEvent(event)
        option=QStyleOptionButton();self.initStyleOption(option)
        rect=QRectF(self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator,option,self)).adjusted(1,1,-1,-1)
        painter=QPainter(self);painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor('#f2f7fc' if self.isEnabled() else '#8a9eaf'),2))
        painter.setBrush(QColor('#6bdfc6' if self.isChecked() else '#344f69'))
        painter.drawRoundedRect(rect,3,3)
        if self.isChecked():
            painter.setPen(QPen(QColor('#102a2b'),3,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
            painter.drawLine(QPointF(rect.left()+5,rect.center().y()),QPointF(rect.left()+9,rect.bottom()-5))
            painter.drawLine(QPointF(rect.left()+9,rect.bottom()-5),QPointF(rect.right()-4,rect.top()+5))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush);painter.setPen(QPen(QColor('#6bdfc6'),1,Qt.PenStyle.DotLine));painter.drawRect(rect.adjusted(-1,-1,1,1))
        painter.end()
