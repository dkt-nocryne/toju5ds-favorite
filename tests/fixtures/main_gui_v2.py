# coding: utf-8

import tkinter
from tkinter import ttk
import csv
import copy

favorite = ["スライム","死者","ワンワン","シルフ","リザードマン","悪魔","こうもり","コボルト","海洋生物","スネーク","亡霊","鳥","竜","植物","ダルマン","精霊"]

def loadimg():
   imagedata = {}
   imagefile = open("./imagefile.csv","r", encoding="shift_jis")
   csv_array = csv.reader(imagefile)
   for obj in csv_array:
      if obj[0] == "name":
         continue
      if obj[0] == "":
         continue
      imagedata[obj[0]] = tkinter.PhotoImage(file="images/"+obj[1]).zoom(3,3)
   return imagedata

def loadfav():
   favdata = {}
   favfile = open("./favlist.csv","r", encoding="shift_jis")
   csv_array = csv.reader(favfile)
   for obj in csv_array:
      if obj[0] == "name":
          continue
      if obj[0] == "":
          continue
      stage_array = []
      tmp = []
      tmp.append(obj[1])
      for stage in range(0,10):
         for i in range(0,3):
            tmp.append(obj[stage*3+i+2])
         stage_array.append(tmp)
         tmp = []
      favdata[obj[0]] = stage_array
   return favdata

def extract_F(even,evenF,oddF):
    counter = 0;
    tmp = []
    EvenOdd = even
    while(counter < len(evenF)):
        if EvenOdd:
            tmp.append(evenF[counter])
        else:
            tmp.append(oddF[counter])
        EvenOdd = not EvenOdd
        counter += 1
    return tmp


def GetFavList(stage,left,right,F_dict):
    evenF = copy.deepcopy(F_dict[left][((stage-1)%10)])
    oddF = copy.deepcopy(F_dict[right][((stage-1)%10)])
    Ans = []
    if (stage % 10) == 1:
        if stage >= 10:
            evenF.pop(0)
            oddF.pop(0)
            Ans = extract_F(True,evenF,oddF)
        else:
            Ans = extract_F(False,evenF,oddF)
    else:
        if stage % 2 == 0:
            Ans = extract_F(False,evenF,oddF)
        else:
            Ans = extract_F(True,evenF,oddF)
    return Ans

def reload_clicked():
    Ans = GetFavList(current_stage,leftf_comb.get(),rightf_comb.get(),favorite_data)
    print(Ans)
    for i in range(0,len(Ans)):
        canvas.create_image(4+i*100,0,image=image_data[Ans[i]],anchor=tkinter.NW)
    if len(Ans) == 3:
        canvas.create_image(304,0,image=none_img,anchor=tkinter.NW)

def ImageReload(event):
    global current_stage
    current_stage = int(stage_comb.get())
    reload_clicked()

def NextStage():
    global current_stage
    current_stage += 1
    if current_stage >31:
        current_stage = 31
    stage_comb.current(current_stage-1)
    reload_clicked()

def PrevStage():
    global current_stage
    current_stage -= 1
    if current_stage <= 0:
        current_stage = 1
    stage_comb.current(current_stage-1)
    reload_clicked()

# main program

stage =  [ str(num) for num in range(1,32)]

# GUI
main_win = tkinter.Tk() #tkinter.tkがGUIのメインウインドウを作成してくれる
main_win.title("toju favorite") #メインフレームのタイトル名を決定
main_win.geometry("404x220") #GUIのウインドウサイズを決定


#選択フレーム
main_frm = ttk.Frame(main_win) #tkiter.ttkからframe()やbutton()を呼び出せる
main_frm.grid(column=0,row=0, sticky=tkinter.NSEW, padx=5,pady=15) #columnはエクセルでいう列 rowは行を表す padx padyは余白の設定

#左F選択ウィジェット
leftf_label = ttk.Label(main_frm, text="左Fを選択")
leftf_comb = ttk.Combobox(main_frm, values=favorite,width=15)
leftf_comb.current(0)
leftf_comb.bind('<<ComboboxSelected>>', ImageReload)

#左F選択ウィジェット
rightf_label = ttk.Label(main_frm, text="右Fを選択")
rightf_comb = ttk.Combobox(main_frm, values=favorite,width=15)
rightf_comb.current(0)
rightf_comb.bind('<<ComboboxSelected>>', ImageReload)

#ステージ選択ウィジェット
stage_label = ttk.Label(main_frm, text="ステージを選択")
stage_comb = ttk.Combobox(main_frm, values=stage,width=10)
stage_comb.current(0)
stage_comb.bind('<<ComboboxSelected>>', ImageReload)

#更新ボタンウィジェット
current_stage = int(stage_comb.get())
#re_btn = ttk.Button(main_frm, text="更新", command = reload_clicked)
left_btn = ttk.Button(main_frm,text="←", command = PrevStage)
right_btn = ttk.Button(main_frm,text="→", command = NextStage)


canvas = tkinter.Canvas(main_win,width=404,height=96)
canvas.place(x=0,y=120)
none_img = tkinter.PhotoImage(file="images/none.png").zoom(3,3)
canvas.create_image(4,0,image=none_img,anchor=tkinter.NW)
canvas.create_image(104,0,image=none_img,anchor=tkinter.NW)
canvas.create_image(204,0,image=none_img,anchor=tkinter.NW)
canvas.create_image(304,0,image=none_img,anchor=tkinter.NW)

#ウィジェットの配置
leftf_label.grid(column=0,row=0,pady=10)
leftf_comb.grid(column=1,row=0,pady=10,padx=5,sticky=tkinter.W)
rightf_label.grid(column=0,row=1,pady=10)
rightf_comb.grid(column=1,row=1,pady=10,padx=5,sticky=tkinter.W)
stage_label.grid(column=2,row=0,padx=20,sticky=tkinter.W)
stage_comb.grid(column=3,row=0,padx=5,sticky=tkinter.W)
#re_btn.grid(column=2,row=1,columnspan=2,sticky=tkinter.EW,padx = 30)
left_btn.grid(column=2,row=1,sticky=tkinter.EW,padx = 20)
right_btn.grid(column=3,row=1,sticky=tkinter.EW,padx = 20)

kari_label_a = ttk.Label(main_frm, text="1順目")
kari_label_b = ttk.Label(main_frm, text="2順目")
kari_label_c = ttk.Label(main_frm, text="3順目")
kari_label_d = ttk.Label(main_frm, text="4順目")

kari_label_a.place(x=30,y=85)
kari_label_b.place(x=130,y=85)
kari_label_c.place(x=230,y=85)
kari_label_d.place(x=330,y=85)


# 配置設定
main_win.columnconfigure(0, weight=1,uniform="group1")
main_win.rowconfigure(0, weight=1,uniform="group1")

image_data = loadimg()
favorite_data = loadfav()

main_win.mainloop()



