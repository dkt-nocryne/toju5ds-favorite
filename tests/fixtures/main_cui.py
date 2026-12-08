# coding: utf-8
import tkinter
import csv
import copy

favorite = ["スライム","死者","ワンワン","シルフ","リザードマン","悪魔","こうもり","コボルト","海洋生物","スネーク","亡霊","鳥","竜","植物","ダルマン","精霊"]

def loadcsv():
   imagedata = {}
   imagefile = open("./imagefile.csv","r", encoding="shift_jis")
   csv_array = csv.reader(imagefile)
   for obj in csv_array:
      if obj[0] == "name":
         continue
      if obj[0] == "":
         continue
      imagedata[obj[0]] = obj[1]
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

# main program

#image_data = loadcsv()
favorite_data = loadfav()

text = ""
for i, name in enumerate(favorite):
    text += "[" + str(i) + ": " + favorite[i] + "], "
print(text)
print("左クリックは何を選んだ？")
left_click = int(input())
print("右クリックは何を選んだ？")
right_click = int(input())
print("左:"+ favorite[left_click], "右:" + favorite[right_click])

while(True):
    print("今何ステージ？")
    stage = int(input())
    Ans = GetFavList(stage,favorite[left_click],favorite[right_click],favorite_data)
    print(Ans)