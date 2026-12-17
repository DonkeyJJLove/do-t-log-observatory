// Add this file to unmodified pinned Porcupine source checkout.
package porcupine
import (
    "encoding/json"
    "fmt"
    "path/filepath"
    "strconv"
    "strings"
    "syscall"
    "testing"
    "time"
)
func d27cpu() int64 {
    var r syscall.Rusage
    if err:=syscall.Getrusage(syscall.RUSAGE_SELF,&r); err!=nil { panic(err) }
    return r.Utime.Nano()+r.Stime.Nano()
}
func TestD27Bench(t *testing.T) {
    paths,err:=filepath.Glob("test_data/jepsen/etcd_*.log");if err!=nil||len(paths)!=102 {t.Fatalf("expected 102 histories, got %d: %v",len(paths),err)}
    data:=make([][]Event,len(paths)); ids:=make([]int,len(paths));for i,p:=range paths {
        data[i]=parseJepsenLog(p)
        ids[i],err=strconv.Atoi(strings.TrimSuffix(strings.TrimPrefix(filepath.Base(p),"etcd_"),".log"));if err!=nil {t.Fatal(err)}
    }
    out:=make(map[int]bool,len(paths))
    c:=d27cpu();w:=time.Now()
    for i,events:=range data {out[ids[i]]=CheckEvents(etcdModel,events)}
    elapsed:=time.Since(w).Nanoseconds();cpu:=d27cpu()-c
    row,err:=json.Marshal(map[string]interface{}{"cpu_ns":cpu,"wall_ns":elapsed,"decisions":out});if err!=nil {t.Fatal(err)}
    fmt.Printf("D27JSON %s\n",row)
}
